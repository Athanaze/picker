import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  CollisionGroups,
  makeCollisionGroups,
  type BerryInfo,
  type BerryState,
  type IPhysicsWorld,
  type QuatTuple,
  type SolidCollisionPrimitive,
  type Vec3Tuple,
} from '../types/sim';
import type { TraceBerrySnapshot } from '../types/trace';
import { createRng, getPlantTextures, type PlantTextureSet } from './FoliageTextures';
import { evalSphereVsCapsule, evalSphereVsSolid, type SolidHitResult } from './CanePhysics';

// ============================================================================
// Shared Live Sun & Daylight Uniforms for Velvety Peach-Fuzz + Backlit SSS Shader
// ============================================================================

export const SHARED_FRUIT_LIGHT_UNIFORMS = {
  uSunDir: { value: new THREE.Vector3(-0.55, 0.65, 0.52).normalize() },
  uSunIntensity: { value: 2.2 },
  uAmbientScale: { value: 0.92 },
};

export function updateSharedFruitSunLighting(
  sunDir: THREE.Vector3,
  sunIntensity: number,
  ambientScale: number,
): void {
  if (sunDir.lengthSq() > 1e-6) {
    SHARED_FRUIT_LIGHT_UNIFORMS.uSunDir.value.copy(sunDir).normalize();
  }
  SHARED_FRUIT_LIGHT_UNIFORMS.uSunIntensity.value = Math.max(0, sunIntensity);
  SHARED_FRUIT_LIGHT_UNIFORMS.uAmbientScale.value = THREE.MathUtils.clamp(ambientScale, 0, 1);
}

export function updateSharedFruitAmbientScale(ambientScale: number): void {
  const clamped = THREE.MathUtils.clamp(ambientScale, 0, 1);
  SHARED_FRUIT_LIGHT_UNIFORMS.uAmbientScale.value = clamped;
  SHARED_FRUIT_LIGHT_UNIFORMS.uSunIntensity.value = clamped * 2.2;
}

// ============================================================================
// Procedural 62-Drupelet Tightly-Packed Aggregate Berry Geometry Cache
// ============================================================================

interface DrupeletPlacement {
  x: number;
  y: number;
  z: number;
  rx: number;
  ry: number;
  rz: number;
}

const BERRY_VARIANT_COUNT = 3;
let cachedBerryGeometries: THREE.BufferGeometry[] | null = null;
let cachedCompanionBerryGeometry: THREE.BufferGeometry | null = null;
let cachedHairGeometries: THREE.BufferGeometry[] | null = null;
let cachedReceptacleGeometry: THREE.BufferGeometry | null = null;
let cachedCalyxGeometry: THREE.BufferGeometry | null = null;
let cachedPedicelGeometry: THREE.BufferGeometry | null = null;
let cachedReceptacleMaterial: THREE.MeshStandardMaterial | null = null;
let cachedCalyxMaterial: THREE.MeshStandardMaterial | null = null;
let cachedPedicelMaterial: THREE.MeshStandardMaterial | null = null;
let cachedHairMaterial: THREE.MeshBasicMaterial | null = null;

function buildAggregateDrupeletGeometry(variantIndex: number): {
  berryGeo: THREE.BufferGeometry;
  hairGeo: THREE.BufferGeometry;
} {
  const rng = createRng(7401 + variantIndex * 919);
  const goldenAngle = 2.399963229728653;

  // 7 densely packed tiers = 62 plump drupelets in a rounded thimble-dome silhouette (height ~ 1.06x width)!
  const tiers: Array<{
    count: number;
    y: number;
    ringR: number;
    dRadius: number;
    yScale: number;
    angleOffset: number;
  }> = [
    { count: 9, y: -0.0016, ringR: 0.0067, dRadius: 0.00248, yScale: 0.94, angleOffset: 0.0 },
    { count: 12, y: -0.0040, ringR: 0.0074, dRadius: 0.00256, yScale: 0.98, angleOffset: goldenAngle * 1 },
    { count: 12, y: -0.0068, ringR: 0.0075, dRadius: 0.00260, yScale: 1.0, angleOffset: goldenAngle * 2 },
    { count: 11, y: -0.0096, ringR: 0.0069, dRadius: 0.00258, yScale: 0.98, angleOffset: goldenAngle * 3 },
    { count: 9, y: -0.0121, ringR: 0.0056, dRadius: 0.00252, yScale: 0.96, angleOffset: goldenAngle * 4 },
    { count: 6, y: -0.0142, ringR: 0.0036, dRadius: 0.00245, yScale: 0.95, angleOffset: goldenAngle * 5 },
    { count: 3, y: -0.0155, ringR: 0.0014, dRadius: 0.00238, yScale: 0.93, angleOffset: goldenAngle * 6 },
  ];

  const drupelets: DrupeletPlacement[] = [];
  for (let tIdx = 0; tIdx < tiers.length; tIdx++) {
    const tier = tiers[tIdx];
    for (let i = 0; i < tier.count; i++) {
      const baseAngle = tier.angleOffset + (i / tier.count) * Math.PI * 2;
      const angle = baseAngle + (rng() - 0.5) * 0.12;
      const rJitter = 1.0 + (rng() - 0.5) * 0.055;
      const yJitter = (rng() - 0.5) * 0.0005;
      const sJitter = 0.95 + rng() * 0.12;

      const rr = tier.ringR * rJitter;
      const dr = tier.dRadius * sJitter;

      drupelets.push({
        x: Math.cos(angle) * rr,
        y: tier.y + yJitter,
        z: Math.sin(angle) * rr,
        rx: dr * (0.98 + rng() * 0.08),
        ry: dr * tier.yScale * (0.96 + rng() * 0.08),
        rz: dr * (0.98 + rng() * 0.08),
      });
    }
  }

  const lonSegs = 8;
  const latSegs = 5;
  const vertsPerDrup = (lonSegs + 1) * (latSegs + 1);
  const indsPerDrup = lonSegs * latSegs * 6;

  const cavSegs = 14;
  const cavRings = 4;
  const cavVerts = (cavSegs + 1) * (cavRings + 1);
  const cavInds = cavSegs * cavRings * 6;

  const coreSegs = 14;
  const coreRings = 6;
  const coreVerts = (coreSegs + 1) * (coreRings + 1);
  const coreInds = coreSegs * coreRings * 6;

  const totalVerts = drupelets.length * vertsPerDrup + cavVerts + coreVerts;
  const totalInds = drupelets.length * indsPerDrup + cavInds + coreInds;

  const positions = new Float32Array(totalVerts * 3);
  const normals = new Float32Array(totalVerts * 3);
  const uvs = new Float32Array(totalVerts * 2);
  const colors = new Float32Array(totalVerts * 3);
  const indices = new Uint32Array(totalInds);

  let vCursor = 0;
  let iCursor = 0;

  for (let dIdx = 0; dIdx < drupelets.length; dIdx++) {
    const d = drupelets[dIdx];
    const baseVertex = vCursor;
    const drupTint = 0.95 + rng() * 0.1;

    for (let iy = 0; iy <= latSegs; iy++) {
      const vFrac = iy / latSegs;
      const phi = vFrac * Math.PI;
      const sinPhi = Math.sin(phi);
      const cosPhi = Math.cos(phi);

      for (let ix = 0; ix <= lonSegs; ix++) {
        const uFrac = ix / lonSegs;
        const theta = uFrac * Math.PI * 2;
        const cosTheta = Math.cos(theta);
        const sinTheta = Math.sin(theta);

        const lx = sinPhi * cosTheta;
        const ly = cosPhi;
        const lz = sinPhi * sinTheta;

        const vx = d.x + lx * d.rx;
        const vy = d.y + ly * d.ry;
        const vz = d.z + lz * d.rz;

        let nx = lx / d.rx;
        let ny = ly / d.ry;
        let nz = lz / d.rz;
        const nLen = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
        nx /= nLen;
        ny /= nLen;
        nz /= nLen;

        let creviceOcc = 0;
        for (let other = 0; other < drupelets.length; other++) {
          if (other === dIdx) continue;
          const o = drupelets[other];
          const dx = vx - o.x;
          const dy = vy - o.y;
          const dz = vz - o.z;
          const distSq = dx * dx + dy * dy + dz * dz;
          const avgR = (o.rx + o.ry + o.rz) / 3;
          const thresh = avgR + 0.0014;
          if (distSq < thresh * thresh) {
            const dist = Math.sqrt(distSq);
            const occ = 1 - Math.max(0, dist - avgR) / 0.0014;
            if (occ > creviceOcc) creviceOcc = occ;
          }
        }

        const radOut = Math.sqrt(vx * vx + vz * vz);
        const radialNormalDot = radOut > 1e-5 ? (nx * vx + nz * vz) / radOut : 0;
        const innerShade = radialNormalDot < 0 ? 0.68 : 0.88 + 0.12 * radialNormalDot;

        const ao = Math.max(0.56, (1.0 - creviceOcc * 0.38) * innerShade) * drupTint;
        const p3 = vCursor * 3;
        positions[p3] = vx;
        positions[p3 + 1] = vy;
        positions[p3 + 2] = vz;

        normals[p3] = nx;
        normals[p3 + 1] = ny;
        normals[p3 + 2] = nz;

        const p2 = vCursor * 2;
        uvs[p2] = uFrac * 1.4;
        uvs[p2 + 1] = vFrac * 1.4;

        colors[p3] = Math.min(1.06, ao * 1.05);
        colors[p3 + 1] = Math.min(1.0, ao * (0.62 + 0.38 * (1 - creviceOcc)));
        colors[p3 + 2] = Math.min(1.0, ao * (0.66 + 0.34 * (1 - creviceOcc)));

        vCursor++;
      }
    }

    for (let iy = 0; iy < latSegs; iy++) {
      for (let ix = 0; ix < lonSegs; ix++) {
        const a = baseVertex + iy * (lonSegs + 1) + ix;
        const b = a + 1;
        const c = a + (lonSegs + 1);
        const dIdxV = c + 1;

        indices[iCursor++] = a;
        indices[iCursor++] = b;
        indices[iCursor++] = c;
        indices[iCursor++] = b;
        indices[iCursor++] = dIdxV;
        indices[iCursor++] = c;
      }
    }
  }

  const coreBaseVert = vCursor;
  for (let ir = 0; ir <= coreRings; ir++) {
    const t = ir / coreRings;
    const y = -0.0014 - t * 0.0144;
    const r = Math.pow(Math.sin(Math.pow(1 - t, 0.58) * Math.PI * 0.84), 0.72) * 0.0074 * (t < 0.1 ? 0.92 : 1.0);
    for (let is = 0; is <= coreSegs; is++) {
      const ang = (is / coreSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);

      const p3 = vCursor * 3;
      positions[p3] = ca * r;
      positions[p3 + 1] = y;
      positions[p3 + 2] = sa * r;

      normals[p3] = ca * 0.92;
      normals[p3 + 1] = -0.38 * t;
      normals[p3 + 2] = sa * 0.92;

      const p2 = vCursor * 2;
      uvs[p2] = is / coreSegs;
      uvs[p2 + 1] = t;

      colors[p3] = 0.72;
      colors[p3 + 1] = 0.30;
      colors[p3 + 2] = 0.36;
      vCursor++;
    }
  }
  for (let ir = 0; ir < coreRings; ir++) {
    for (let is = 0; is < coreSegs; is++) {
      const a = coreBaseVert + ir * (coreSegs + 1) + is;
      const b = a + 1;
      const c = a + (coreSegs + 1);
      const dV = c + 1;
      indices[iCursor++] = a;
      indices[iCursor++] = b;
      indices[iCursor++] = c;
      indices[iCursor++] = b;
      indices[iCursor++] = dV;
      indices[iCursor++] = c;
    }
  }

  const cavBaseVert = vCursor;
  for (let ir = 0; ir <= cavRings; ir++) {
    const t = ir / cavRings;
    const y = -0.0005 - t * 0.0124;
    const r = 0.0052 * (1 - t * 0.78);
    for (let is = 0; is <= cavSegs; is++) {
      const ang = (is / cavSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);

      const p3 = vCursor * 3;
      positions[p3] = ca * r;
      positions[p3 + 1] = y;
      positions[p3 + 2] = sa * r;

      normals[p3] = -ca * 0.94;
      normals[p3 + 1] = 0.34;
      normals[p3 + 2] = -sa * 0.94;

      const p2 = vCursor * 2;
      uvs[p2] = is / cavSegs;
      uvs[p2 + 1] = t;

      const shade = 0.48 - t * 0.22;
      colors[p3] = shade * 1.15;
      colors[p3 + 1] = shade * 0.55;
      colors[p3 + 2] = shade * 0.65;

      vCursor++;
    }
  }

  for (let ir = 0; ir < cavRings; ir++) {
    for (let is = 0; is < cavSegs; is++) {
      const a = cavBaseVert + ir * (cavSegs + 1) + is;
      const b = a + 1;
      const c = a + (cavSegs + 1);
      const dV = c + 1;
      indices[iCursor++] = a;
      indices[iCursor++] = c;
      indices[iCursor++] = b;
      indices[iCursor++] = b;
      indices[iCursor++] = c;
      indices[iCursor++] = dV;
    }
  }

  const berryGeo = new THREE.BufferGeometry();
  berryGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  berryGeo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
  berryGeo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  berryGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  berryGeo.setIndex(new THREE.BufferAttribute(indices, 1));
  berryGeo.computeBoundingSphere();

  const hairPositions: number[] = [];
  for (let dIdx = 0; dIdx < drupelets.length; dIdx++) {
    if (rng() > 0.42) continue;
    const d = drupelets[dIdx];
    const dir = new THREE.Vector3(d.x, (d.y + 0.008) * 0.4, d.z).normalize();
    const start = new THREE.Vector3(
      d.x + dir.x * d.rx * 0.9,
      d.y + dir.y * d.ry * 0.9,
      d.z + dir.z * d.rz * 0.9,
    );
    const len = 0.0012 + rng() * 0.0011;
    const tip = start
      .clone()
      .addScaledVector(dir, len)
      .add(new THREE.Vector3((rng() - 0.5) * 0.0007, -0.0005, (rng() - 0.5) * 0.0007));

    const side = new THREE.Vector3(-dir.z, 0.2, dir.x).normalize().multiplyScalar(0.00014);
    const p0 = start.clone().add(side);
    const p1 = start.clone().sub(side);

    hairPositions.push(p0.x, p0.y, p0.z, p1.x, p1.y, p1.z, tip.x, tip.y, tip.z);
  }

  const hairGeo = new THREE.BufferGeometry();
  hairGeo.setAttribute('position', new THREE.Float32BufferAttribute(hairPositions, 3));
  hairGeo.computeVertexNormals();

  return { berryGeo, hairGeo };
}

/**
 * Lightweight LOD1 aggregate drupelet geometry specifically for instanced non-detachable
 * companion cluster berries (~948 triangles vs 5,240 for hero interactive berries — 5.5x faster
 * GPU/SwiftShader rendering while keeping the authentic bumpy aggregate raspberry silhouette,
 * crevice AO vertex colors, and outward CCW normals!).
 */
function buildCompanionDrupeletGeometry(): THREE.BufferGeometry {
  const rng = createRng(99173);
  const drupelets: DrupeletPlacement[] = [];

  const tiers = [
    { y: -0.0020, ringR: 0.0063, count: 7, dRadius: 0.0033, yScale: 1.04 },
    { y: -0.0056, ringR: 0.0074, count: 8, dRadius: 0.0034, yScale: 1.06 },
    { y: -0.0096, ringR: 0.0071, count: 7, dRadius: 0.0033, yScale: 1.06 },
    { y: -0.0134, ringR: 0.0055, count: 5, dRadius: 0.0031, yScale: 1.05 },
    { y: -0.0165, ringR: 0.0024, count: 3, dRadius: 0.0029, yScale: 1.02 },
  ];

  let phase = 0.25;
  for (const tier of tiers) {
    phase += Math.PI / tier.count;
    for (let i = 0; i < tier.count; i++) {
      const angle = phase + (i / tier.count) * Math.PI * 2 + (rng() - 0.5) * 0.14;
      const rr = tier.ringR * (0.95 + rng() * 0.10);
      const dr = tier.dRadius * (0.95 + rng() * 0.10);
      drupelets.push({
        x: Math.cos(angle) * rr,
        y: tier.y + (rng() - 0.5) * 0.0007,
        z: Math.sin(angle) * rr,
        rx: dr,
        ry: dr * tier.yScale,
        rz: dr,
      });
    }
  }

  const lonSegs = 5;
  const latSegs = 3;
  const vertsPerDrup = (lonSegs + 1) * (latSegs + 1);
  const indsPerDrup = lonSegs * latSegs * 6;

  // Compact solid inner flesh core prevents any light leaks between drupelets without needing a hollow cavity
  const coreSegs = 8;
  const coreRings = 3;
  const coreVerts = (coreSegs + 1) * (coreRings + 1);
  const coreInds = coreSegs * coreRings * 6;

  const totalVerts = drupelets.length * vertsPerDrup + coreVerts;
  const totalInds = drupelets.length * indsPerDrup + coreInds;

  const positions = new Float32Array(totalVerts * 3);
  const normals = new Float32Array(totalVerts * 3);
  const uvs = new Float32Array(totalVerts * 2);
  const colors = new Float32Array(totalVerts * 3);
  const indices = new Uint32Array(totalInds);

  let vCursor = 0;
  let iCursor = 0;

  for (let dIdx = 0; dIdx < drupelets.length; dIdx++) {
    const d = drupelets[dIdx];
    const baseVertex = vCursor;
    const drupTint = 0.95 + rng() * 0.10;

    for (let iy = 0; iy <= latSegs; iy++) {
      const vFrac = iy / latSegs;
      const phi = vFrac * Math.PI;
      const sinPhi = Math.sin(phi);
      const cosPhi = Math.cos(phi);

      for (let ix = 0; ix <= lonSegs; ix++) {
        const uFrac = ix / lonSegs;
        const theta = uFrac * Math.PI * 2;
        const cosTheta = Math.cos(theta);
        const sinTheta = Math.sin(theta);

        const lx = sinPhi * cosTheta;
        const ly = cosPhi;
        const lz = sinPhi * sinTheta;

        const vx = d.x + lx * d.rx;
        const vy = d.y + ly * d.ry;
        const vz = d.z + lz * d.rz;

        let nx = lx / d.rx;
        let ny = ly / d.ry;
        let nz = lz / d.rz;
        const nLen = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
        nx /= nLen;
        ny /= nLen;
        nz /= nLen;

        let creviceOcc = 0;
        for (let other = 0; other < drupelets.length; other++) {
          if (other === dIdx) continue;
          const o = drupelets[other];
          const dx = vx - o.x;
          const dy = vy - o.y;
          const dz = vz - o.z;
          const distSq = dx * dx + dy * dy + dz * dz;
          const avgR = (o.rx + o.ry + o.rz) / 3;
          const thresh = avgR + 0.0016;
          if (distSq < thresh * thresh) {
            const dist = Math.sqrt(distSq);
            const occ = 1 - Math.max(0, dist - avgR) / 0.0016;
            if (occ > creviceOcc) creviceOcc = occ;
          }
        }

        const radOut = Math.sqrt(vx * vx + vz * vz);
        const radialNormalDot = radOut > 1e-5 ? (nx * vx + nz * vz) / radOut : 0;
        const innerShade = radialNormalDot < 0 ? 0.68 : 0.88 + 0.12 * radialNormalDot;
        const ao = Math.max(0.56, (1.0 - creviceOcc * 0.38) * innerShade) * drupTint;

        const p3 = vCursor * 3;
        positions[p3] = vx;
        positions[p3 + 1] = vy;
        positions[p3 + 2] = vz;
        normals[p3] = nx;
        normals[p3 + 1] = ny;
        normals[p3 + 2] = nz;

        const p2 = vCursor * 2;
        uvs[p2] = uFrac * 1.4;
        uvs[p2 + 1] = vFrac * 1.4;

        colors[p3] = Math.min(1.06, ao * 1.05);
        colors[p3 + 1] = Math.min(1.0, ao * (0.62 + 0.38 * (1 - creviceOcc)));
        colors[p3 + 2] = Math.min(1.0, ao * (0.66 + 0.34 * (1 - creviceOcc)));
        vCursor++;
      }
    }

    for (let iy = 0; iy < latSegs; iy++) {
      for (let ix = 0; ix < lonSegs; ix++) {
        const a = baseVertex + iy * (lonSegs + 1) + ix;
        const b = a + 1;
        const c = a + (lonSegs + 1);
        const dIdxV = c + 1;
        indices[iCursor++] = a;
        indices[iCursor++] = b;
        indices[iCursor++] = c;
        indices[iCursor++] = b;
        indices[iCursor++] = dIdxV;
        indices[iCursor++] = c;
      }
    }
  }

  const coreBaseVert = vCursor;
  for (let ir = 0; ir <= coreRings; ir++) {
    const t = ir / coreRings;
    const y = -0.0014 - t * 0.0148;
    const r = Math.pow(Math.sin(Math.pow(1 - t, 0.58) * Math.PI * 0.84), 0.72) * 0.0072;
    for (let is = 0; is <= coreSegs; is++) {
      const ang = (is / coreSegs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const p3 = vCursor * 3;
      positions[p3] = ca * r;
      positions[p3 + 1] = y;
      positions[p3 + 2] = sa * r;
      normals[p3] = ca * 0.92;
      normals[p3 + 1] = -0.38 * t;
      normals[p3 + 2] = sa * 0.92;
      const p2 = vCursor * 2;
      uvs[p2] = is / coreSegs;
      uvs[p2 + 1] = t;
      colors[p3] = 0.72;
      colors[p3 + 1] = 0.30;
      colors[p3 + 2] = 0.36;
      vCursor++;
    }
  }
  for (let ir = 0; ir < coreRings; ir++) {
    for (let is = 0; is < coreSegs; is++) {
      const a = coreBaseVert + ir * (coreSegs + 1) + is;
      const b = a + 1;
      const c = a + (coreSegs + 1);
      const dV = c + 1;
      indices[iCursor++] = a;
      indices[iCursor++] = b;
      indices[iCursor++] = c;
      indices[iCursor++] = b;
      indices[iCursor++] = dV;
      indices[iCursor++] = c;
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  geo.setIndex(new THREE.BufferAttribute(indices, 1));
  geo.computeBoundingSphere();
  return geo;
}

function buildReceptacleGeometry(): THREE.BufferGeometry {
  const points: THREE.Vector2[] = [
    new THREE.Vector2(0.0002, 0.0005),
    new THREE.Vector2(0.0046, 0.0000),
    new THREE.Vector2(0.0047, -0.0022),
    new THREE.Vector2(0.0042, -0.0052),
    new THREE.Vector2(0.0033, -0.0084),
    new THREE.Vector2(0.0021, -0.0106),
    new THREE.Vector2(0.0010, -0.0117),
    new THREE.Vector2(0.00001, -0.0122),
  ];
  const geo = new THREE.LatheGeometry(points, 18);
  const idx = geo.getIndex();
  if (idx) {
    const arr = idx.array;
    for (let i = 0; i < arr.length; i += 3) {
      const tmp = arr[i + 1];
      arr[i + 1] = arr[i + 2];
      arr[i + 2] = tmp;
    }
    idx.needsUpdate = true;
  }
  geo.computeVertexNormals();
  return geo;
}

function buildCalyxGeometry(): THREE.BufferGeometry {
  const sepalCount = 5;
  const lenSegs = 6;
  const widSegs = 2;
  const vertsPerSepal = (lenSegs + 1) * (widSegs + 1);
  const indsPerSepal = lenSegs * widSegs * 6;

  const positions = new Float32Array(sepalCount * vertsPerSepal * 3);
  const uvs = new Float32Array(sepalCount * vertsPerSepal * 2);
  const indices = new Uint32Array(sepalCount * indsPerSepal);

  let vCursor = 0;
  let iCursor = 0;

  for (let s = 0; s < sepalCount; s++) {
    const baseAngle = (s / sepalCount) * Math.PI * 2 + 0.18;
    const ca = Math.cos(baseAngle);
    const sa = Math.sin(baseAngle);
    const taX = -sa;
    const taZ = ca;
    const sepalLen = 0.0132 + (s % 2) * 0.0018;
    const curlUp = 0.0044 + ((s * 3) % 5) * 0.0006;
    const baseV = vCursor;

    for (let il = 0; il <= lenSegs; il++) {
      const t = il / lenSegs;
      const halfW = 0.0034 * Math.sin(Math.pow(1 - t, 0.72) * Math.PI * 0.78) * (1 - t * 0.8);
      const rad = 0.0024 + t * sepalLen;
      const y = 0.0008 - Math.sin(t * Math.PI * 0.58) * 0.0014 + Math.pow(t, 2.1) * curlUp;

      for (let iw = 0; iw <= widSegs; iw++) {
        const u = iw / widSegs;
        const lat = (u - 0.5) * 2 * halfW;
        const cupY = -Math.abs(u - 0.5) * 0.0005;

        const p3 = vCursor * 3;
        positions[p3] = ca * rad + taX * lat;
        positions[p3 + 1] = y + cupY;
        positions[p3 + 2] = sa * rad + taZ * lat;

        const p2 = vCursor * 2;
        uvs[p2] = u;
        uvs[p2 + 1] = t;
        vCursor++;
      }
    }

    for (let il = 0; il < lenSegs; il++) {
      for (let iw = 0; iw < widSegs; iw++) {
        const a = baseV + il * (widSegs + 1) + iw;
        const b = a + 1;
        const c = a + (widSegs + 1);
        const d = c + 1;
        indices[iCursor++] = a;
        indices[iCursor++] = c;
        indices[iCursor++] = b;
        indices[iCursor++] = b;
        indices[iCursor++] = c;
        indices[iCursor++] = d;
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  geo.setIndex(new THREE.BufferAttribute(indices, 1));
  geo.computeVertexNormals();
  return geo;
}

/**
 * Slender tapered fuzzy-green fruiting pedicel stem spanning y = 0 (spur attachment pivot)
 * down to y = -1.0 (calyx receptacle crown), scaled vertically by `pedicelLength` (~1.8–2.4 cm).
 */
function buildPedicelGeometry(): THREE.BufferGeometry {
  const geo = new THREE.CylinderGeometry(0.00105, 0.00145, 1.0, 6, 4, false);
  // Shift so top pivot sits at y = 0 and calyx end sits at y = -1.0
  geo.translate(0, -0.5, 0);
  const pos = geo.attributes.position as THREE.BufferAttribute;
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i); // 0 .. -1
    const t = Math.max(0, Math.min(1, -y));
    // Subtle organic pedicel bow (~0.7 mm lateral bow at mid-stem)
    pos.setX(i, pos.getX(i) + Math.sin(t * Math.PI) * 0.0007);
  }
  geo.computeVertexNormals();
  return geo;
}

function ensureSharedFruitAssets(textures: PlantTextureSet): void {
  if (!cachedBerryGeometries) {
    cachedBerryGeometries = [];
    cachedHairGeometries = [];
    for (let i = 0; i < BERRY_VARIANT_COUNT; i++) {
      const { berryGeo, hairGeo } = buildAggregateDrupeletGeometry(i);
      cachedBerryGeometries.push(berryGeo);
      cachedHairGeometries.push(hairGeo);
    }
  }
  if (!cachedReceptacleGeometry) {
    cachedReceptacleGeometry = buildReceptacleGeometry();
  }
  if (!cachedCalyxGeometry) {
    cachedCalyxGeometry = buildCalyxGeometry();
  }
  if (!cachedPedicelGeometry) {
    cachedPedicelGeometry = buildPedicelGeometry();
  }
  if (!cachedReceptacleMaterial) {
    cachedReceptacleMaterial = new THREE.MeshStandardMaterial({
      color: 0xf7f1df,
      map: textures.receptacleMap,
      normalMap: textures.receptacleNormalMap,
      normalScale: new THREE.Vector2(0.95, 0.95),
      roughnessMap: textures.receptacleRoughnessMap,
      roughness: 0.54,
      envMapIntensity: 0.45,
      metalness: 0.0,
    });
  }
  if (!cachedCalyxMaterial) {
    cachedCalyxMaterial = new THREE.MeshStandardMaterial({
      map: textures.calyxMap,
      normalMap: textures.calyxNormalMap,
      normalScale: new THREE.Vector2(0.75, 0.75),
      roughness: 0.80,
      envMapIntensity: 0.35,
      metalness: 0.0,
      side: THREE.DoubleSide,
    });
  }
  if (!cachedPedicelMaterial) {
    cachedPedicelMaterial = new THREE.MeshStandardMaterial({
      color: 0x6f9b46,
      roughness: 0.84,
      envMapIntensity: 0.22,
      metalness: 0.0,
    });
  }
  if (!cachedHairMaterial) {
    cachedHairMaterial = new THREE.MeshBasicMaterial({
      color: 0xf4c4cc,
      transparent: true,
      opacity: 0.22,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
  }
}

export function getSharedDrupeletGeometry(variant = 0): THREE.BufferGeometry {
  ensureSharedFruitAssets(getPlantTextures());
  return cachedBerryGeometries![Math.abs(variant) % BERRY_VARIANT_COUNT];
}

export function getSharedCompanionDrupeletGeometry(): THREE.BufferGeometry {
  if (!cachedCompanionBerryGeometry) {
    cachedCompanionBerryGeometry = buildCompanionDrupeletGeometry();
  }
  return cachedCompanionBerryGeometry;
}

export function getSharedCalyxGeometryAndMat(): {
  geometry: THREE.BufferGeometry;
  material: THREE.MeshStandardMaterial;
} {
  ensureSharedFruitAssets(getPlantTextures());
  return { geometry: cachedCalyxGeometry!, material: cachedCalyxMaterial! };
}

export function disposeSharedFruitAssets(): void {
  cachedBerryGeometries?.forEach((g) => g.dispose());
  cachedCompanionBerryGeometry?.dispose();
  cachedHairGeometries?.forEach((g) => g.dispose());
  cachedReceptacleGeometry?.dispose();
  cachedCalyxGeometry?.dispose();
  cachedPedicelGeometry?.dispose();
  cachedReceptacleMaterial?.dispose();
  cachedCalyxMaterial?.dispose();
  cachedPedicelMaterial?.dispose();
  cachedHairMaterial?.dispose();
  cachedBerryGeometries = null;
  cachedCompanionBerryGeometry = null;
  cachedHairGeometries = null;
  cachedReceptacleGeometry = null;
  cachedCalyxGeometry = null;
  cachedPedicelGeometry = null;
  cachedReceptacleMaterial = null;
  cachedCalyxMaterial = null;
  cachedPedicelMaterial = null;
  cachedHairMaterial = null;
}

// ============================================================================
// Photographic Rubus idaeus Palette + Kelvin-Voigt Soft-Body Biomechanics
// ============================================================================

interface RipenessVisuals {
  baseColor: THREE.Color;
  sssColor: THREE.Color;
  sssStrength: number;
  fuzzColor: THREE.Color;
  fuzzStrength: number;
  specularColor: THREE.Color;
  specularIntensity: number;
  roughness: number;
  clearcoat: number;
  clearcoatRoughness: number;
  envMapIntensity: number;
  scaleFactor: number;
  calyxScale: number;
  detachmentForceN: number;
  bruiseThresholdN: number;
  /** Kelvin-Voigt soft-body elastic modulus (N/m equivalent: ~180 ripe, ~120 overripe, ~580 unripe) */
  stiffnessK: number;
  /** Elastic strain limit before permanent plastic bruising begins (~0.14 ripe) */
  yieldStrain: number;
  /** Catastrophic rupture/squish strain (~0.34 ripe) */
  ruptureStrain: number;
}

const COLOR_UNRIPE_LOW = new THREE.Color(0x749456);
const COLOR_UNRIPE_HIGH = new THREE.Color(0x9ab078);
const COLOR_PEACH_LOW = new THREE.Color(0xedb092);
const COLOR_PEACH_HIGH = new THREE.Color(0xe4846c);
const COLOR_RIPE_LOW = new THREE.Color(0xdf0b3c);
const COLOR_RIPE_HIGH = new THREE.Color(0xb6062d);
const COLOR_OVERRIPE = new THREE.Color(0x7c0524);
const COLOR_BRUISED = new THREE.Color(0x3a0412);
const COLOR_SQUISHED = new THREE.Color(0x2e010b);

function computeRipenessVisuals(ripeness: number, jitter: number): RipenessVisuals {
  const r = Math.max(0, Math.min(1, ripeness));
  const baseColor = new THREE.Color();
  const sssColor = new THREE.Color();
  const fuzzColor = new THREE.Color();
  const specularColor = new THREE.Color(0xff9eb4);
  const specularIntensity = 0.14;
  let sssStrength = 0.0;
  let fuzzStrength = 0.16;
  let roughness = 0.54;
  const clearcoat = 0.001; // > 0: same shader variant as a wet / ruptured berry (no program compile mid-run)
  const clearcoatRoughness = 0.55;
  const envMapIntensity = 0.04;
  let scaleFactor = 1.0;
  let calyxScale = 1.04;
  let detachmentForceN = 0.5;
  let bruiseThresholdN = 1.2;
  let stiffnessK = 180;
  let yieldStrain = 0.14;
  let ruptureStrain = 0.34;

  if (r < 0.32) {
    const t = r / 0.32;
    baseColor.copy(COLOR_UNRIPE_LOW).lerp(COLOR_UNRIPE_HIGH, t);
    sssColor.setHex(0x88a850);
    sssStrength = 0.10;
    fuzzColor.setHex(0xcadab6);
    fuzzStrength = 0.22;
    specularColor.setHex(0xc6d8aa);
    roughness = 0.72 - t * 0.04;
    scaleFactor = 0.76 + t * 0.12;
    calyxScale = 1.24;
    detachmentForceN = 3.55 - t * 0.45 + jitter * 0.25;
    bruiseThresholdN = 2.6;
    stiffnessK = 580 - t * 80;
    yieldStrain = 0.24;
    ruptureStrain = 0.52;
  } else if (r < 0.64) {
    const t = (r - 0.32) / 0.32;
    baseColor.copy(COLOR_PEACH_LOW).lerp(COLOR_PEACH_HIGH, t);
    sssColor.setHex(0xf28264);
    sssStrength = 0.16 + t * 0.06;
    fuzzColor.setHex(0xffd0ba);
    fuzzStrength = 0.20;
    specularColor.setHex(0xffd2b8);
    roughness = 0.68;
    scaleFactor = 0.90 + t * 0.10;
    calyxScale = 1.12;
    detachmentForceN = 1.65 - t * 0.48 + jitter * 0.14;
    bruiseThresholdN = 1.55;
    stiffnessK = 340 - t * 90;
    yieldStrain = 0.18;
    ruptureStrain = 0.40;
  } else if (r < 0.88) {
    const t = (r - 0.64) / 0.24;
    baseColor.copy(COLOR_RIPE_LOW).lerp(COLOR_RIPE_HIGH, t);
    sssColor.setHex(0xe8083c);
    sssStrength = 0.28;
    fuzzColor.setHex(0xff7494);
    fuzzStrength = 0.18;
    specularColor.setHex(0xff8ea6);
    roughness = 0.54;
    scaleFactor = 1.04 + t * 0.10;
    calyxScale = 1.04;
    detachmentForceN = 0.58 - t * 0.18 + jitter * 0.06;
    bruiseThresholdN = 0.95;
    stiffnessK = 190 - t * 30;
    yieldStrain = 0.175;
    ruptureStrain = 0.34;
  } else {
    const t = (r - 0.88) / 0.12;
    baseColor.copy(COLOR_RIPE_HIGH).lerp(COLOR_OVERRIPE, t);
    sssColor.setHex(0xc00634);
    sssStrength = 0.22;
    fuzzColor.setHex(0xe65c7e);
    fuzzStrength = 0.14;
    specularColor.setHex(0xf27894);
    roughness = 0.52;
    scaleFactor = 1.09 + t * 0.08;
    calyxScale = 1.02;
    detachmentForceN = 0.4 - t * 0.06 + jitter * 0.04;
    bruiseThresholdN = 0.72;
    stiffnessK = 125 - t * 20;
    yieldStrain = 0.135;
    ruptureStrain = 0.28;
  }

  return {
    baseColor,
    sssColor,
    sssStrength,
    fuzzColor,
    fuzzStrength,
    specularColor,
    specularIntensity,
    roughness,
    clearcoat,
    clearcoatRoughness,
    envMapIntensity,
    scaleFactor,
    calyxScale,
    detachmentForceN: Math.max(0.28, detachmentForceN),
    bruiseThresholdN,
    stiffnessK,
    yieldStrain,
    ruptureStrain,
  };
}

interface FruitSoftBodyUniforms {
  uSssColor: { value: THREE.Color };
  uSssStrength: { value: number };
  uFuzzColor: { value: THREE.Color };
  uFuzzStrength: { value: number };
  uBruise: { value: number };
  uIndentPts: { value: THREE.Vector3[] };
  uIndentDirs: { value: THREE.Vector3[] };
  uIndentDepths: { value: number[] };
  uPlasticPts: { value: THREE.Vector3[] };
  uPlasticDirs: { value: THREE.Vector3[] };
  uPlasticDepths: { value: number[] };
}

function attachVelvetSSSShader(
  mat: THREE.MeshPhysicalMaterial,
  perBerryUniforms: FruitSoftBodyUniforms,
): void {
  mat.customProgramCacheKey = () => 'rubus-drupelet-velvet-sss-local-dent-v3';
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uSunDir = SHARED_FRUIT_LIGHT_UNIFORMS.uSunDir;
    shader.uniforms.uSunIntensity = SHARED_FRUIT_LIGHT_UNIFORMS.uSunIntensity;
    shader.uniforms.uAmbientScale = SHARED_FRUIT_LIGHT_UNIFORMS.uAmbientScale;
    shader.uniforms.uSssColor = perBerryUniforms.uSssColor;
    shader.uniforms.uSssStrength = perBerryUniforms.uSssStrength;
    shader.uniforms.uFuzzColor = perBerryUniforms.uFuzzColor;
    shader.uniforms.uFuzzStrength = perBerryUniforms.uFuzzStrength;
    shader.uniforms.uBruise = perBerryUniforms.uBruise;
    shader.uniforms.uIndentPts = perBerryUniforms.uIndentPts;
    shader.uniforms.uIndentDirs = perBerryUniforms.uIndentDirs;
    shader.uniforms.uIndentDepths = perBerryUniforms.uIndentDepths;
    shader.uniforms.uPlasticPts = perBerryUniforms.uPlasticPts;
    shader.uniforms.uPlasticDirs = perBerryUniforms.uPlasticDirs;
    shader.uniforms.uPlasticDepths = perBerryUniforms.uPlasticDepths;

    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <common>',
        `#include <common>
uniform vec3 uIndentPts[4];
uniform vec3 uIndentDirs[4];
uniform float uIndentDepths[4];
uniform vec3 uPlasticPts[4];
uniform vec3 uPlasticDirs[4];
uniform float uPlasticDepths[4];
varying float vLocalDentBruise;`,
      )
      .replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
vLocalDentBruise = 0.0;
{
  vec3 rubusCom = vec3( 0.0, -0.0092, 0.0 );
  for ( int k = 0; k < 4; k++ ) {
    float depthE = uIndentDepths[k];
    if ( depthE > 0.00005 ) {
      vec3 dVec = transformed - uIndentPts[k];
      float d2 = dot( dVec, dVec );
      float w = exp( -d2 / 0.000108 );
      transformed += uIndentDirs[k] * ( depthE * w );
      vec3 relC = transformed - rubusCom;
      float axComp = dot( relC, uIndentDirs[k] );
      vec3 radPerp = relC - uIndentDirs[k] * axComp;
      float rLen = length( radPerp );
      if ( rLen > 0.0005 ) {
        float belt = ( 1.0 - w ) * exp( -abs( axComp ) / 0.0072 );
        transformed += ( radPerp / rLen ) * ( depthE * 0.32 * belt );
      }
    }
    float depthP = uPlasticDepths[k];
    if ( depthP > 0.00005 ) {
      vec3 pVec = transformed - uPlasticPts[k];
      float p2 = dot( pVec, pVec );
      float wp = exp( -p2 / 0.000084 );
      transformed += uPlasticDirs[k] * ( depthP * wp );
      vLocalDentBruise += clamp( ( depthP / 0.0028 ) * wp, 0.0, 1.0 );
    }
  }
  vLocalDentBruise = clamp( vLocalDentBruise, 0.0, 1.0 );
}`,
      );

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
uniform vec3 uSunDir;
uniform float uSunIntensity;
uniform float uAmbientScale;
uniform vec3 uSssColor;
uniform float uSssStrength;
uniform vec3 uFuzzColor;
uniform float uFuzzStrength;
uniform float uBruise;
varying float vLocalDentBruise;`,
      )
      .replace(
        '#include <color_fragment>',
        `#include <color_fragment>
if ( vLocalDentBruise > 0.02 ) {
  diffuseColor.rgb = mix( diffuseColor.rgb, vec3( 0.09, 0.002, 0.012 ), clamp( vLocalDentBruise * 0.84, 0.0, 0.88 ) );
}`,
      )
      .replace(
        '#include <opaque_fragment>',
        `{
  vec3 rubusSunView = normalize( ( viewMatrix * vec4( uSunDir, 0.0 ) ).xyz );
  float rubusNdotV = saturate( dot( geometryNormal, geometryViewDir ) );
  float rubusDaylight = saturate( uSunIntensity * 0.45 ) * saturate( ( uAmbientScale - 0.08 ) / 0.92 );
  float rubusBruiseMask = max( uBruise, vLocalDentBruise );

  float rubusBack = pow( saturate( dot( geometryViewDir, -rubusSunView ) ), 2.4 ) * 0.78
                  + saturate( dot( -geometryNormal, rubusSunView ) * 0.6 + 0.4 ) * 0.42;
  float rubusWrap = saturate( ( dot( geometryNormal, rubusSunView ) + 0.65 ) / 1.65 );
  vec3 rubusSSS = uSssColor * uSssStrength * ( rubusBack * 0.60 + rubusWrap * 0.40 ) * rubusDaylight * ( 1.0 - rubusBruiseMask * 0.75 );

  float rubusFresnel = pow( 1.0 - rubusNdotV, 4.2 );
  float rubusRimLit = saturate( uAmbientScale * 0.45 + saturate( dot( geometryNormal, rubusSunView ) * 0.5 + 0.5 ) * rubusDaylight * 0.75 );
  vec3 rubusFuzz = uFuzzColor * uFuzzStrength * rubusFresnel * rubusRimLit * ( 1.0 - rubusBruiseMask * 0.70 );
  // Subtle wet bruised spot sheen right inside permanently dented drupelets
  float rubusWetSpec = pow( rubusNdotV, 6.0 ) * vLocalDentBruise * 0.08;

  outgoingLight += rubusSSS + rubusFuzz + vec3( rubusWetSpec * 0.9, rubusWetSpec * 0.25, rubusWetSpec * 0.35 );
}
#include <opaque_fragment>`,
      );
  };
}

// ============================================================================
// Soft-Body Finger Contact Types & Scratch Math
// ============================================================================

export interface PadContactSample {
  solid: SolidCollisionPrimitive;
  fingerIndex: 0 | 1 | 2 | 3 | -1; // -1 for palm/arm
  penetration: number;
  signedDist: number;
  /** Outward from pad INTO berry */
  normal: THREE.Vector3;
  closestOnPad: THREE.Vector3;
  padVelocity: THREE.Vector3;
  normalForceN: number;
}

export interface DebugFingerContact {
  pos: Vec3Tuple;
  normal: Vec3Tuple;
  forceN: number;
  fingerIndex: number;
  berryId: string;
}

export interface SoftBodyPinchResult {
  contactFingerCount: number;
  isPinched: boolean;
  detachedNow: boolean;
  rupturedNow: boolean;
  totalNormalForceN: number;
  pinchAxisWorld: THREE.Vector3;
  perFingerForcesN: [number, number, number, number];
  perFingerDepthM: [number, number, number, number];
  rupturingFingers: [boolean, boolean, boolean, boolean];
  debugContacts: DebugFingerContact[];
}

export interface RaspberryFruitOptions {
  id: string;
  bushId: string;
  caneId: string;
  ripeness: number;
  variantIndex: number;
  sizeMultiplier: number;
  /** Flexible visible green pedicel stem length in meters (0.0 for legacy traces; ~0.018–0.022 m for Focus Lab & dense bushes) */
  pedicelLength?: number;
  /**
   * Exact size (base scale) instead of the ripeness size x sizeMultiplier: a cluster berry promoted to a full fruit keeps
   * the size, calyx and colour it was drawn with (exact hand-over, see RaspberryPlant.promoteCompanionById)
   */
  fixedBaseScale?: number;
  calyxScale?: number;
  baseColorHex?: number;
  /**
   * Fixed rotation of the receptacle + berry relative to the pedicel end (pedicel frame). Default: none, the berry hangs
   * along its pedicel. A promoted cluster berry's pedicel is its twig, which leaves the spur at an angle (even upward!)
   * while the berry hangs (nearly) straight down.
   */
  mountQuat?: THREE.Quaternion;
  physicsWorld: IPhysicsWorld;
  detachedParentGroup: THREE.Group;
  onPullApplied?: (forceWorld: THREE.Vector3) => void;
  /** Direct positional displacement callback onto the parent fruiting spur when calyx/pedicel/maxed-pedicel is pushed */
  onSpurDisplace?: (deltaWorld: THREE.Vector3) => void;
  onDetached?: (berry: RaspberryFruit) => void;
  onRuptured?: (berry: RaspberryFruit, worldPos: THREE.Vector3, pinchAxis: THREE.Vector3) => void;
}

const _tmpVecA = new THREE.Vector3();
const _tmpVecB = new THREE.Vector3();
const _tmpVecC = new THREE.Vector3();
const _tmpVecD = new THREE.Vector3();
const _tmpCalyxEscape = new THREE.Vector3();
const _tmpSpurNudge = new THREE.Vector3();
const _tmpPedMid = new THREE.Vector3();
const _tmpOverflow = new THREE.Vector3();
const _tmpQuat = new THREE.Quaternion();
const _tmpQuatInv = new THREE.Quaternion();
const _tmpDir = new THREE.Vector3();
const _tmpSweptDelta = new THREE.Vector3();
const _tmpSweptVel = new THREE.Vector3();
const _tmpLocalPt = new THREE.Vector3();
const _tmpLocalDir = new THREE.Vector3();
const _tmpSwingEuler = new THREE.Euler(0, 0, 0, 'XYZ');
const _tmpSwingQuat = new THREE.Quaternion();
const _tmpMountQuat = new THREE.Quaternion();
const _tmpInvBaseQuat = new THREE.Quaternion();
const _tmpLocalDelta = new THREE.Vector3();
const _tmpResEscape = new THREE.Vector3();
const _tmpResP0 = new THREE.Vector3();
const _tmpResJx = new THREE.Vector3();
const _tmpResJz = new THREE.Vector3();
const _upY = new THREE.Vector3(0, 1, 0);
const _zeroVec = new THREE.Vector3(0, 0, 0);
const _hitTmp: SolidHitResult = {
  penetrating: false,
  penetration: 0,
  signedDist: 1,
  normal: new THREE.Vector3(),
  closestOnSolid: new THREE.Vector3(),
};
const _prevCapScratch: SolidCollisionPrimitive = {
  id: '_prev_pad',
  kind: 'capsule',
  role: 'finger_pad',
  a: [0, 0, 0],
  b: [0, 0, 0],
  radius: 0.0092,
};

const BERRY_MASS_KG = 0.0045;
/**
 * Small Rapier ball radius margin (m) applied ONLY while a berry is resting inside the HarvestBin
 * (`state === 'binned'`), and removed immediately if it leaves the bin. Rapier's default 1.0 mm linear error
 * deadband otherwise settles stacked 18-23 mm berries 1.15-1.27 mm into each other; +0.35 mm per binned berry
 * (+0.70 mm pair diameter) lets Rapier settle stacks naturally at 0.30-0.63 mm true overlap (< 0.80 mm bin
 * constraint allowance) with zero post-step pumping, zero pile creep, and zero change to free-falling berries.
 */
const BINNED_RAPIER_MARGIN_M = 0.00035;
/**
 * Linear damping of a free (falling / rolling) berry. Air drag on a ~4.5 g, ~10 mm berry is
 * F = 0.5 rho Cd A v^2 ~= 9e-5 v^2 N, i.e. an equivalent linear rate of ~0.05 /s at 2-3 m/s (< 2 % of g): the berry
 * falls at g (0.5 g t^2 within ~1 %). The former 2.0 /s capped the fall at ~g/2 = 4.9 m/s (17 % short after 0.3 s).
 * The in-bin settle damping (4.6 once resting in the bin) is separate.
 */
const BERRY_AIR_LINEAR_DAMPING = 0.05;
/** A detached 'falling' berry slower than this (m/s) for FALL_REST_CONFIRM_SEC has come to rest (e.g. on a crossbar) */
const FALL_REST_SPEED_MPS = 0.03;
const FALL_REST_CONFIRM_SEC = 0.5;
const BERRY_COULOMB_MU = 1.35;
/** Robot collider roles that a hanging berry / calyx / pedicel must never be passed through by */
function isRobotSolidRole(role: SolidCollisionPrimitive['role']): boolean {
  return role === 'finger_pad' || role === 'palm' || role === 'wrist_cam' || role === 'arm';
}
/**
 * Elastic dimple a rubber finger pad may press into a NON-grasped attached berry while the open hand envelops it or
 * the fingers are closing on it (before the opposing pad arrives). Beyond it the pad pushes the berry on its stem.
 * Only finger pads get it: the rigid palm shell, wrist camera pod and arm links never sink into fruit.
 */
const PAD_SOFT_DENT_M = 0.0015;
/** Free-swing pedicel limit (rad, ~55 deg) */
const PEDICEL_MAX_SWING_RAD = 0.96;
/**
 * A rigid robot part pressing on a berry whose spur can yield no further bends the soft pedicel past its free-swing
 * limit, up to ~77 deg; the stem spring returns it to <= 55 deg once the contact ends.
 */
const PEDICEL_CONTACT_MAX_SWING_RAD = 1.35;
/**
 * Residual robot-into-berry depth after the stem has bent as far as it can (m): the berry is knocked off its
 * receptacle (it cannot stay attached inside the hand), then falls under gravity.
 */
const KNOCK_OFF_RESIDUAL_M = 0.001;

export class RaspberryFruit {
  public readonly id: string;
  public readonly bushId: string;
  public readonly caneId: string;
  public readonly ripeness: number;
  public readonly detachmentForceN: number;
  public readonly bruiseThresholdN: number;
  public readonly physicalRadius: number;
  public readonly pedicelLength: number;

  /** Group attached to lateral pedicel pivot: holds flexible green pedicel + white conical receptacle + starry 5-pointed calyx permanently. */
  public readonly stemAttachmentGroup: THREE.Group;
  /** 2-DOF damped flexible pendulum pivot rotating the green pedicel + berry when poked or bumped by neighbors! */
  private readonly pedicelPivotGroup: THREE.Group;
  /** Receptacle + calyx mount sitting at (0, -pedicelLength, 0) at the tip of the flexible green pedicel. */
  private readonly receptacleMountGroup: THREE.Group;
  /** Outer transform node for the berry (moves from receptacleMountGroup to detachedParentGroup on detach). */
  public readonly fruitGroup: THREE.Group;
  /** Directional volume-preserving squish tensor pivot centered on the berry's COM! */
  private readonly deformPivot: THREE.Group;
  private readonly deformCounterRot: THREE.Group;

  private readonly berryMesh: THREE.Mesh;
  private readonly hairMesh: THREE.Mesh;
  private readonly berryMaterial: THREE.MeshPhysicalMaterial;
  private readonly shaderUniforms: FruitSoftBodyUniforms;
  private readonly visuals: RipenessVisuals;
  private readonly baseScale: number;
  private readonly physicsWorld: IPhysicsWorld;
  private readonly detachedParentGroup: THREE.Group;
  private readonly onPullApplied?: (forceWorld: THREE.Vector3) => void;
  private readonly onSpurDisplace?: (deltaWorld: THREE.Vector3) => void;
  private readonly onDetached?: (berry: RaspberryFruit) => void;
  private readonly onRuptured?: (
    berry: RaspberryFruit,
    worldPos: THREE.Vector3,
    pinchAxis: THREE.Vector3,
  ) => void;

  private state: BerryState = 'attached';
  private bruiseLevel = 0;
  private elasticStrain = 0;
  private plasticStrain = 0;
  private squished = false;
  private contactFingerCount = 0;
  private appliedPullForceN = 0;
  private pullStrain = 0;
  /** Visible axial slip-off down the creamy-white conical receptacle (0..0.009 m) during pull! */
  private pullOffsetM = 0;
  private wetness = 0;

  // 2-DOF flexible pedicel pendulum state (world-aligned X/Z swing angles, up to 55 deg = 0.96 rad!)
  private pedicelSwingX = 0;
  private pedicelSwingZ = 0;
  private pedicelVelX = 0;
  private pedicelVelZ = 0;
  private readonly pedicelAnchorWorldPos = new THREE.Vector3();
  private readonly baseStemDroopQuat = new THREE.Quaternion();

  /** Dominant 3D pinch compression axis in world space (smoothed for silky directional squish) */
  private readonly squeezeAxisWorld = new THREE.Vector3(1, 0, 0);
  private readonly prevBerryWorldPos = new THREE.Vector3();
  private readonly berryVelocity = new THREE.Vector3();

  private rigidBody: RAPIER.RigidBody | null = null;
  private collider: RAPIER.Collider | null = null;

  private readonly receptacleWorldPos = new THREE.Vector3();
  private readonly berryWorldPos = new THREE.Vector3();
  private readonly berryWorldQuat = new THREE.Quaternion();
  private readonly stemWorldQuat = new THREE.Quaternion();
  /** Receptacle + berry rotation relative to the pedicel end (RaspberryFruitOptions.mountQuat), or null */
  private readonly mountQuat: THREE.Quaternion | null;
  private readonly strainOffsetLocal = new THREE.Vector3();

  private detachedAgeSec = 0;
  private binStableSec = 0;
  private hasBinRapierMargin = false;
  /** Sim seconds a 'falling' berry has been at rest (above the ground, outside the bin) */
  private fallRestSec = 0;
  private heldLossGraceFrames = 0;
  /** Previous-frame opposing-pad grasp memory for anti-tunneling swept pulls on coarse dt (0.05s) frames */
  private wasPinchedPrevFrame = false;
  private prevPinchNormalForceN = 0;
  /** World-space opposing-pad midpoint when attached grasp first engaged */
  private graspStartPocketWorldPos: THREE.Vector3 | null = null;
  /** Rigid wrist/palm world anchor when attached grasp first engaged (0.000 m drift during stationary finger close/open!) */
  private graspStartPalmWorldPos: THREE.Vector3 | null = null;
  /** Grace frames while attached pull is active so a 1-frame pad flicker never wipes grasp anchor */
  private attachedGraspGraceFrames = 0;
  /** True while opposing pads hold a genuine grasp on this berry (used to exempt grasped berry from side-poke clearance) */
  private isCurrentlyGrasped = false;
  /** Static rigid trellis prims (steel wires / posts / crossbars / staples) near this berry, see `setStaticKeepOut` */
  private staticKeepOut: SolidCollisionPrimitive[] | null = null;
  /** True during gentle open-hand envelop / actively closing grasp so open fingers never flick target berry sideways */
  private suppressHardPokeClearance = false;
  /** Previous frame handClosure for computing closureRate (distinguishes actively closing grasp from statically tucked side_poke!) */
  private prevHandClosure = 0;
  /** Captured opposing finger pad IDs while held so fast carries never suffer false drops */
  private heldPadPairIds: [string, string] | null = null;
  /** Set by the post-step robot clearance when the berry / calyx / pedicel touched a robot part this frame */
  private robotContactThisFrame = false;
  /** A robot part knocked this berry off its stem (it could not yield out of the way) */
  private knockedOff = false;

  constructor(opts: RaspberryFruitOptions) {
    this.id = opts.id;
    this.bushId = opts.bushId;
    this.caneId = opts.caneId;
    this.ripeness = Math.max(0, Math.min(1, opts.ripeness));
    this.pedicelLength = Math.max(0, opts.pedicelLength ?? 0.018);
    this.mountQuat = opts.mountQuat ? opts.mountQuat.clone().normalize() : null;
    this.physicsWorld = opts.physicsWorld;
    this.detachedParentGroup = opts.detachedParentGroup;
    this.onPullApplied = opts.onPullApplied;
    this.onSpurDisplace = opts.onSpurDisplace;
    this.onDetached = opts.onDetached;
    this.onRuptured = opts.onRuptured;

    const textures = getPlantTextures();
    ensureSharedFruitAssets(textures);

    const rng = createRng(this.id.split('').reduce((acc, c) => (acc * 31 + c.charCodeAt(0)) | 0, 17));
    this.visuals = computeRipenessVisuals(this.ripeness, rng() - 0.5);
    this.detachmentForceN = this.visuals.detachmentForceN;
    this.bruiseThresholdN = this.visuals.bruiseThresholdN;
    if (opts.calyxScale !== undefined) this.visuals.calyxScale = opts.calyxScale;
    if (opts.baseColorHex !== undefined) this.visuals.baseColor.setHex(opts.baseColorHex);
    this.baseScale = opts.fixedBaseScale ?? this.visuals.scaleFactor * opts.sizeMultiplier;
    this.physicalRadius = Math.max(0.0085, 0.0096 * this.baseScale);

    // 1. Stem attachment group (world-aligned anchor -> 2-DOF pedicelPivotGroup -> green pedicel + white conical receptacle + starry calyx)
    this.stemAttachmentGroup = new THREE.Group();
    this.stemAttachmentGroup.name = `receptacle_${this.id}`;
    this.stemAttachmentGroup.userData.berryId = this.id;

    this.pedicelPivotGroup = new THREE.Group();
    this.pedicelPivotGroup.name = `pedicel_pivot_${this.id}`;
    this.stemAttachmentGroup.add(this.pedicelPivotGroup);

    if (this.pedicelLength > 0.001) {
      const pedicelMesh = new THREE.Mesh(cachedPedicelGeometry!, cachedPedicelMaterial!);
      pedicelMesh.scale.set(1, this.pedicelLength, 1);
      pedicelMesh.castShadow = false;
      pedicelMesh.receiveShadow = true;
      this.pedicelPivotGroup.add(pedicelMesh);
    }

    this.receptacleMountGroup = new THREE.Group();
    this.receptacleMountGroup.position.set(0, -this.pedicelLength, 0);
    if (this.mountQuat) this.receptacleMountGroup.quaternion.copy(this.mountQuat);
    this.pedicelPivotGroup.add(this.receptacleMountGroup);

    const receptacleMesh = new THREE.Mesh(cachedReceptacleGeometry!, cachedReceptacleMaterial!);
    receptacleMesh.scale.setScalar(this.baseScale * 0.98);
    receptacleMesh.castShadow = true;
    receptacleMesh.receiveShadow = true;
    this.receptacleMountGroup.add(receptacleMesh);

    const calyxMesh = new THREE.Mesh(cachedCalyxGeometry!, cachedCalyxMaterial!);
    calyxMesh.scale.setScalar(this.baseScale * this.visuals.calyxScale);
    calyxMesh.castShadow = true;
    calyxMesh.receiveShadow = true;
    this.receptacleMountGroup.add(calyxMesh);

    // 2. 62-drupelet velvety raspberry with directional 3D volume-preserving squish pivot at COM + GPU local indentation!
    this.fruitGroup = new THREE.Group();
    this.fruitGroup.name = `berry_${this.id}`;
    this.fruitGroup.userData.berryId = this.id;

    // Center deformPivot on the berry's local COM (y = -0.0092) so squishing compresses symmetrically around center!
    this.deformPivot = new THREE.Group();
    this.deformPivot.position.set(0, -0.0092, 0);
    this.deformCounterRot = new THREE.Group();
    this.deformCounterRot.position.set(0, 0, 0);
    this.deformPivot.add(this.deformCounterRot);
    this.fruitGroup.add(this.deformPivot);

    const vIdx = Math.abs(opts.variantIndex) % BERRY_VARIANT_COUNT;
    this.shaderUniforms = {
      uSssColor: { value: this.visuals.sssColor.clone() },
      uSssStrength: { value: this.visuals.sssStrength },
      uFuzzColor: { value: this.visuals.fuzzColor.clone() },
      uFuzzStrength: { value: this.visuals.fuzzStrength },
      uBruise: { value: 0 },
      uIndentPts: {
        value: [
          new THREE.Vector3(),
          new THREE.Vector3(),
          new THREE.Vector3(),
          new THREE.Vector3(),
        ],
      },
      uIndentDirs: {
        value: [
          new THREE.Vector3(1, 0, 0),
          new THREE.Vector3(-1, 0, 0),
          new THREE.Vector3(0, 0, 1),
          new THREE.Vector3(0, 0, -1),
        ],
      },
      uIndentDepths: { value: [0, 0, 0, 0] },
      uPlasticPts: {
        value: [
          new THREE.Vector3(),
          new THREE.Vector3(),
          new THREE.Vector3(),
          new THREE.Vector3(),
        ],
      },
      uPlasticDirs: {
        value: [
          new THREE.Vector3(1, 0, 0),
          new THREE.Vector3(-1, 0, 0),
          new THREE.Vector3(0, 0, 1),
          new THREE.Vector3(0, 0, -1),
        ],
      },
      uPlasticDepths: { value: [0, 0, 0, 0] },
    };

    this.berryMaterial = new THREE.MeshPhysicalMaterial({
      color: this.visuals.baseColor.clone(),
      map: textures.drupeletMap,
      normalMap: textures.drupeletNormalMap,
      normalScale: new THREE.Vector2(0.42, 0.42),
      roughnessMap: textures.drupeletRoughnessMap,
      roughness: this.visuals.roughness,
      metalness: 0.0,
      clearcoat: this.visuals.clearcoat,
      clearcoatRoughness: this.visuals.clearcoatRoughness,
      envMapIntensity: this.visuals.envMapIntensity,
      ior: 1.36,
      specularIntensity: this.visuals.specularIntensity,
      specularColor: this.visuals.specularColor.clone(),
      vertexColors: true,
    });
    attachVelvetSSSShader(this.berryMaterial, this.shaderUniforms);

    this.berryMesh = new THREE.Mesh(cachedBerryGeometries![vIdx], this.berryMaterial);
    this.berryMesh.position.set(0, 0.0092, 0);
    this.berryMesh.userData.berryId = this.id;
    this.berryMesh.castShadow = true;
    this.berryMesh.receiveShadow = true;
    this.deformCounterRot.add(this.berryMesh);

    this.hairMesh = new THREE.Mesh(cachedHairGeometries![vIdx], cachedHairMaterial!);
    this.hairMesh.position.set(0, 0.0092, 0);
    this.hairMesh.castShadow = false;
    this.deformCounterRot.add(this.hairMesh);

    this.fruitGroup.scale.setScalar(this.baseScale);
    this.receptacleMountGroup.add(this.fruitGroup);
  }

  public getPedicelDeflectionRad(): number {
    return Math.hypot(this.pedicelSwingX, this.pedicelSwingZ);
  }

  public getPullOffsetM(): number {
    return this.pullOffsetM;
  }

  /**
   * Pushes this attached berry smoothly aside on its 2-DOF flexible pedicel (used for both
   * single-finger/palm/arm side-pokes AND 2-pass berry-to-berry cluster collision repulsion!).
   * When `hardNonPenetration = true` (direct robot poke), positional escape is NEVER throttled behind
   * a moving finger, and any overflow past 55 deg (or vertical escape) directly bends the parent spur!
   * Only angular velocity stays damped & clamped (<= 2.2 rad/s) so berries never whip after release.
   */
  public applyClusterRepulsion(
    deltaWorld: THREE.Vector3,
    dt = 1 / 60,
    noVelocityKick = false,
    hardNonPenetration = false,
    maxSwingRad = PEDICEL_MAX_SWING_RAD,
    allowSpurOverflow = true,
  ): boolean {
    if (this.state !== 'attached') return false;
    const safeDt = Math.max(1 / 120, Math.min(0.05, dt));
    // For hero berries (mountQuat === null), pedicel hangs world -Y so world X/Z maps directly to swing Z/X.
    // For promoted cluster berries (mountQuat !== null), the twig can point in any 3D direction (even upward!),
    // so swing occurs in the twig's own rest frame (where local -Y always points along the twig) -> exact 3D sign!
    let effLen: number;
    let dLocalX: number;
    let dLocalY: number;
    let dLocalZ: number;
    if (this.mountQuat) {
      _tmpInvBaseQuat.copy(this.baseStemDroopQuat).invert();
      _tmpLocalDelta.copy(deltaWorld).applyQuaternion(_tmpInvBaseQuat);
      dLocalX = _tmpLocalDelta.x;
      dLocalY = _tmpLocalDelta.y;
      dLocalZ = _tmpLocalDelta.z;
      _tmpVecA.set(0, -0.0092 * this.baseScale, 0).applyQuaternion(this.mountQuat);
      effLen = Math.max(0.016, this.pedicelLength - _tmpVecA.y);
    } else {
      dLocalX = deltaWorld.x;
      dLocalY = deltaWorld.y;
      dLocalZ = deltaWorld.z;
      effLen = Math.max(0.016, this.pedicelLength + 0.0092 * this.baseScale);
    }
    let dAz = dLocalX / effLen;
    let dAx = -dLocalZ / effLen;

    if (!hardNonPenetration) {
      // Smoothly cap per-step angular increment for soft neighbor yielding / gentle envelop
      const maxStepAng = (noVelocityKick ? 6.0 : 4.2) * safeDt;
      const stepMag = Math.hypot(dAx, dAz);
      if (stepMag > maxStepAng) {
        const s = maxStepAng / stepMag;
        dAx *= s;
        dAz *= s;
      }
    }

    this.pedicelSwingX += dAx;
    this.pedicelSwingZ += dAz;

    let displacedSpur = false;
    const maxAng = maxSwingRad; // ~55 deg natural pedicel deflection limit (extended only under a rigid robot push)
    const angMag = Math.hypot(this.pedicelSwingX, this.pedicelSwingZ);
    if (angMag > maxAng) {
      const excessAng = angMag - maxAng;
      const s = maxAng / angMag;
      if (hardNonPenetration && allowSpurOverflow && this.onSpurDisplace && excessAng > 1e-4) {
        // Forward 100% of maxed-out pedicel overflow directly to parent cane & spur so the WHOLE branch bends aside!
        const overflowDist = excessAng * effLen;
        const dxNorm = this.pedicelSwingZ / angMag;
        const dzNorm = -this.pedicelSwingX / angMag;
        _tmpOverflow.set(dxNorm * overflowDist, dLocalY, dzNorm * overflowDist);
        if (this.mountQuat) _tmpOverflow.applyQuaternion(this.baseStemDroopQuat);
        this.onSpurDisplace(_tmpOverflow);
        this.pedicelAnchorWorldPos.add(_tmpOverflow);
        displacedSpur = true;
      }
      this.pedicelSwingX *= s;
      this.pedicelSwingZ *= s;
    } else if (hardNonPenetration && allowSpurOverflow && this.onSpurDisplace && Math.abs(dLocalY) > 0.001) {
      // Axial finger escape along the pedicel cannot be solved by X/Z swing alone -> bend parent spur!
      _tmpOverflow.set(0, dLocalY, 0);
      if (this.mountQuat) _tmpOverflow.applyQuaternion(this.baseStemDroopQuat);
      this.onSpurDisplace(_tmpOverflow);
      this.pedicelAnchorWorldPos.add(_tmpOverflow);
      displacedSpur = true;
    }

    if (!noVelocityKick) {
      // Gently match finger speed via damped lerp (NEVER accumulate wild +/-9 rad/s velocity kicks!)
      const targetVx = THREE.MathUtils.clamp(dAx / safeDt, -2.0, 2.0);
      const targetVz = THREE.MathUtils.clamp(dAz / safeDt, -2.0, 2.0);
      this.pedicelVelX = THREE.MathUtils.lerp(this.pedicelVelX, targetVx, 0.18);
      this.pedicelVelZ = THREE.MathUtils.lerp(this.pedicelVelZ, targetVz, 0.18);
      const velMag = Math.hypot(this.pedicelVelX, this.pedicelVelZ);
      if (velMag > 2.2) {
        const vs = 2.2 / velMag;
        this.pedicelVelX *= vs;
        this.pedicelVelZ *= vs;
      }
    }

    // Immediately recompute world position so 2nd cluster repulsion / clearance pass sees the pushed pose!
    this.updateAttachedTransformsFromSwing();
    return displacedSpur;
  }

  /**
   * Post-step positional non-penetration clearance guard for NON-GRASPED attached berries, calyxes & pedicels.
   * Ensures fingers/palms/arms NEVER slice through an ungrasped berry, starry green calyx, or pedicel stem!
   * Returns true if the parent fruiting spur was displaced so caller can refresh spur geometry immediately.
   */
  public enforceNonGraspedSolidClearance(solidObstacles: SolidCollisionPrimitive[], dt: number): boolean {
    this.robotContactThisFrame = false;
    if (this.state !== 'attached' || this.isCurrentlyGrasped) {
      return false;
    }
    // Open-hand envelop / fingers closing on this berry: rubber finger pads may press a small elastic dimple into it
    // (PAD_SOFT_DENT_M) without shoving it off its stem. The rigid palm shell, wrist camera pod and arm links get no
    // such allowance (they used to be exempt as well, so a slowly moving open hand swept 15-20 mm deep through
    // hanging berries, E2E-2).
    const padSoft = this.suppressHardPokeClearance;
    let anySpurMoved = false;

    for (let pass = 0; pass < 4; pass++) {
      _tmpCalyxEscape.set(0, 0, 0);
      _tmpSpurNudge.set(0, 0, 0);
      let berryHit = false;
      let spurHit = false;

      for (let i = 0; i < solidObstacles.length; i++) {
        const sol = solidObstacles[i];
        if (!isRobotSolidRole(sol.role)) continue;
        const dent = padSoft && sol.role === 'finger_pad' ? PAD_SOFT_DENT_M : 0;

        // 1. Berry body clearance (+1.0 mm skin)
        if (evalSphereVsSolid(this.berryWorldPos, this.physicalRadius + 0.001 - dent, sol, _hitTmp)) {
          if (_hitTmp.penetration > 0.0002) {
            _tmpCalyxEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration);
            berryHit = true;
          }
        }

        // 2. Green starry calyx crown clearance (r = 8.2 mm, 1.0x full non-penetration spur handoff!)
        if (evalSphereVsSolid(this.receptacleWorldPos, 0.0082 - dent, sol, _hitTmp)) {
          if (_hitTmp.penetration > 0.0002) {
            _tmpCalyxEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 0.55);
            _tmpSpurNudge.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 1.0);
            berryHit = true;
            spurHit = true;
          }
        }

        // 3. Flexible green pedicel midpoint & anchor stem clearance (r = 4.2 mm / 3.2 mm, 1.0x spur handoff!)
        if (this.pedicelLength > 0.002) {
          _tmpPedMid.copy(this.pedicelAnchorWorldPos).add(this.receptacleWorldPos).multiplyScalar(0.5);
          if (evalSphereVsSolid(_tmpPedMid, 0.0042 - dent, sol, _hitTmp) && _hitTmp.penetration > 0.0002) {
            _tmpSpurNudge.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 1.0);
            spurHit = true;
          }
          if (evalSphereVsSolid(this.pedicelAnchorWorldPos, 0.0032 - dent, sol, _hitTmp) && _hitTmp.penetration > 0.0002) {
            _tmpSpurNudge.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 1.0);
            spurHit = true;
          }
        }
      }

      if (!berryHit && !spurHit) break;
      this.robotContactThisFrame = true;

      if (spurHit && this.onSpurDisplace && _tmpSpurNudge.lengthSq() > 1e-9) {
        this.onSpurDisplace(_tmpSpurNudge);
        this.pedicelAnchorWorldPos.add(_tmpSpurNudge);
        this.updateAttachedTransformsFromSwing();
        anySpurMoved = true;
      }
      if (berryHit && _tmpCalyxEscape.lengthSq() > 1e-9) {
        if (this.applyClusterRepulsion(_tmpCalyxEscape, dt, true, true)) {
          anySpurMoved = true;
        }
      }
    }

    return anySpurMoved;
  }

  /** True if the last enforceNonGraspedSolidClearance() call found this berry / calyx / pedicel touching the robot */
  public hadRobotContactThisFrame(): boolean {
    return this.robotContactThisFrame;
  }

  /**
   * Robot-into-berry depth of this attached, non-grasped berry body / calyx crown (m; finger pads net of their soft
   * dent while the hand envelops or closes on it). Writes the summed escape vector into `outEscape`.
   */
  private robotContactDepth(solidObstacles: SolidCollisionPrimitive[], outEscape: THREE.Vector3): number {
    outEscape.set(0, 0, 0);
    let maxPen = 0;
    const padSoft = this.suppressHardPokeClearance;
    for (let i = 0; i < solidObstacles.length; i++) {
      const sol = solidObstacles[i];
      if (!isRobotSolidRole(sol.role)) continue;
      const dent = padSoft && sol.role === 'finger_pad' ? PAD_SOFT_DENT_M : 0;
      if (evalSphereVsSolid(this.berryWorldPos, this.physicalRadius + 0.0005 - dent, sol, _hitTmp) && _hitTmp.penetration > 1e-5) {
        outEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration);
        if (_hitTmp.penetration - 0.0005 > maxPen) maxPen = _hitTmp.penetration - 0.0005;
      }
      if (evalSphereVsSolid(this.receptacleWorldPos, 0.0065 - dent, sol, _hitTmp) && _hitTmp.penetration > 1e-5) {
        outEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration);
        if (_hitTmp.penetration > maxPen) maxPen = _hitTmp.penetration;
      }
    }
    return maxPen;
  }

  /**
   * Final say on robot-vs-hanging-berry contact each frame, AFTER the spur has yielded what it can (and after the
   * spur's own tube re-sync, which used to put berries back inside the hand, E2E-2): resolves any remaining overlap
   * by bending the soft pedicel alone (no further spur moves), past its 55 deg free swing up to ~77 deg while a rigid
   * part presses on it. The swing increment is solved through the pedicel's true geometry (2x2 Jacobian), so a push
   * from below lifts the berry along its swing arc instead of being ignored like a purely vertical delta. A berry the
   * robot still presses into after that is knocked off (detached, falls under gravity): fruit cannot stay attached
   * inside a palm, camera pod or arm link. Returns true if the berry was knocked off.
   */
  public resolveResidualRobotContact(solidObstacles: SolidCollisionPrimitive[], dt: number): boolean {
    if (this.state !== 'attached' || this.isCurrentlyGrasped) return false;
    let pen = this.robotContactDepth(solidObstacles, _tmpResEscape);
    if (pen <= 0.0001) return false;
    this.robotContactThisFrame = true;
    const h = 0.01;
    for (let pass = 0; pass < 8 && pen > 0.0001; pass++) {
      const sx = this.pedicelSwingX;
      const sz = this.pedicelSwingZ;
      _tmpResP0.copy(this.berryWorldPos);
      // Numerical Jacobian of the berry centre w.r.t. the two swing angles
      this.pedicelSwingX = sx + h;
      this.updateAttachedTransformsFromSwing();
      _tmpResJx.copy(this.berryWorldPos).sub(_tmpResP0).divideScalar(h);
      this.pedicelSwingX = sx;
      this.pedicelSwingZ = sz + h;
      this.updateAttachedTransformsFromSwing();
      _tmpResJz.copy(this.berryWorldPos).sub(_tmpResP0).divideScalar(h);
      this.pedicelSwingZ = sz;
      // Least squares [Jx Jz] d = escape (+ 0.3 mm margin)
      _tmpResEscape.multiplyScalar(1 + 0.0003 / Math.max(1e-6, _tmpResEscape.length()));
      const a11 = _tmpResJx.dot(_tmpResJx);
      const a12 = _tmpResJx.dot(_tmpResJz);
      const a22 = _tmpResJz.dot(_tmpResJz);
      const b1 = _tmpResJx.dot(_tmpResEscape);
      const b2 = _tmpResJz.dot(_tmpResEscape);
      const det = a11 * a22 - a12 * a12;
      if (Math.abs(det) < 1e-12) break;
      let dX = (a22 * b1 - a12 * b2) / det;
      let dZ = (a11 * b2 - a12 * b1) / det;
      const step = Math.hypot(dX, dZ);
      if (step > 0.35) {
        dX *= 0.35 / step;
        dZ *= 0.35 / step;
      }
      this.pedicelSwingX = sx + dX;
      this.pedicelSwingZ = sz + dZ;
      const ang = Math.hypot(this.pedicelSwingX, this.pedicelSwingZ);
      if (ang > PEDICEL_CONTACT_MAX_SWING_RAD) {
        this.pedicelSwingX *= PEDICEL_CONTACT_MAX_SWING_RAD / ang;
        this.pedicelSwingZ *= PEDICEL_CONTACT_MAX_SWING_RAD / ang;
      }
      this.pedicelVelX = 0;
      this.pedicelVelZ = 0;
      this.updateAttachedTransformsFromSwing();
      pen = this.robotContactDepth(solidObstacles, _tmpResEscape);
    }
    if (pen > KNOCK_OFF_RESIDUAL_M) {
      // The stem cannot yield any further: knocked off the receptacle, leaving the robot along the push direction
      _tmpResEscape.normalize().multiplyScalar(0.05);
      this.detach(false, _tmpResEscape);
      this.berryWorldPos.addScaledVector(_tmpResEscape.normalize(), pen + 0.0005);
      this.syncRigidBodyToWorldPos(_tmpResEscape.multiplyScalar(0.05), false);
      this.knockedOff = true;
      return true;
    }
    return false;
  }

  /**
   * Detached and still moving freely: falling, or already counted as binned / dropped (the bin containment check
   * flips the state as soon as the berry is inside the bin volume, ~0.1 m above its floor) but not yet at rest.
   * Drives the trace recorder's dense in-flight keyframes (E2E-V2).
   */
  public isInFlight(): boolean {
    if (this.state === 'falling') return true;
    if ((this.state !== 'binned' && this.state !== 'dropped') || !this.rigidBody) return false;
    const v = this.rigidBody.linvel();
    return v.x * v.x + v.y * v.y + v.z * v.z > 0.08 * 0.08;
  }

  /** True once a robot part knocked this berry off its stem (it could not yield out of the way) */
  public wasKnockedOff(): boolean {
    return this.knockedOff;
  }

  /**
   * Picks, from static rigid trellis prims, those within `reachM` (sway allowance) of this berry's current hanging
   * pose as its keep-out set (none: no per-frame cost), then moves the berry out of any it starts inside.
   */
  public setStaticKeepOut(rigidPrims: readonly SolidCollisionPrimitive[], reachM: number): void {
    let near: SolidCollisionPrimitive[] | null = null;
    for (let i = 0; i < rigidPrims.length; i++) {
      if (evalSphereVsSolid(this.berryWorldPos, this.physicalRadius + reachM, rigidPrims[i], _hitTmp)) {
        (near ??= []).push(rigidPrims[i]);
      }
    }
    this.staticKeepOut = near;
    if (near) this.enforceStaticKeepOut(1 / 60, 12);
  }

  public hasStaticKeepOut(): boolean {
    return this.staticKeepOut !== null;
  }

  /**
   * Keeps an attached (hanging) berry's body outside the rigid steel guide wires and wooden posts/crossbars it hangs
   * next to (+1 mm skin, like the robot clearance): rigid trellis parts do not pass through fruit, and a berry that
   * starts outside them falls/rests on them correctly once detached. Pushes on the flexible pedicel (overflow bends
   * the spur), so the berry rests against the wire instead of hanging through it. Returns true if the spur moved.
   */
  public enforceStaticKeepOut(dt: number, passes = 4): boolean {
    const list = this.staticKeepOut;
    if (list === null || this.state !== 'attached' || this.isCurrentlyGrasped) return false;
    let anySpurMoved = false;
    for (let pass = 0; pass < passes; pass++) {
      _tmpCalyxEscape.set(0, 0, 0);
      let hit = false;
      for (let i = 0; i < list.length; i++) {
        if (
          evalSphereVsSolid(this.berryWorldPos, this.physicalRadius + 0.001, list[i], _hitTmp) &&
          _hitTmp.penetration > 0.0001
        ) {
          _tmpCalyxEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration);
          hit = true;
        }
      }
      if (!hit) break;
      if (this.applyClusterRepulsion(_tmpCalyxEscape, dt, true, true)) anySpurMoved = true;
    }
    return anySpurMoved;
  }

  /**
   * Honest diagnostic check measuring exact millimeter penetration of this berry's calyx/pedicel AND
   * non-grasped berry body against robot solids (finger_pad, palm, wrist_cam, arm).
   */
  public measureSolidPenetration(solidObstacles: SolidCollisionPrimitive[]): {
    calyxPenM: number;
    nonGraspedBerryPenM: number;
  } {
    let calyxPenM = 0;
    let nonGraspedBerryPenM = 0;
    if (this.state !== 'attached' || this.isCurrentlyGrasped) {
      return { calyxPenM, nonGraspedBerryPenM };
    }

    for (let i = 0; i < solidObstacles.length; i++) {
      const sol = solidObstacles[i];
      if (
        sol.role !== 'finger_pad' &&
        sol.role !== 'palm' &&
        sol.role !== 'wrist_cam' &&
        sol.role !== 'arm'
      ) {
        continue;
      }

      if (evalSphereVsSolid(this.berryWorldPos, this.physicalRadius, sol, _hitTmp)) {
        if (_hitTmp.penetration > nonGraspedBerryPenM) nonGraspedBerryPenM = _hitTmp.penetration;
      }
      if (evalSphereVsSolid(this.receptacleWorldPos, 0.0065, sol, _hitTmp)) {
        if (_hitTmp.penetration > calyxPenM) calyxPenM = _hitTmp.penetration;
      }
      if (this.pedicelLength > 0.002) {
        _tmpPedMid.copy(this.pedicelAnchorWorldPos).add(this.receptacleWorldPos).multiplyScalar(0.5);
        if (evalSphereVsSolid(_tmpPedMid, 0.003, sol, _hitTmp)) {
          if (_hitTmp.penetration > calyxPenM) calyxPenM = _hitTmp.penetration;
        }
      }
    }

    return { calyxPenM, nonGraspedBerryPenM };
  }

  private updateAttachedTransformsFromSwing(): void {
    _tmpSwingEuler.set(this.pedicelSwingX, 0, this.pedicelSwingZ, 'XYZ');
    _tmpSwingQuat.setFromEuler(_tmpSwingEuler);

    this.stemAttachmentGroup.position.copy(this.pedicelAnchorWorldPos);
    this.stemAttachmentGroup.quaternion.identity();

    if (this.mountQuat) {
      // Promoted cluster twig: swing in twig rest frame so local -Y always aligns with twig axis (exact 3D for upward twigs!)
      this.pedicelPivotGroup.quaternion.copy(this.baseStemDroopQuat).multiply(_tmpSwingQuat);
    } else {
      this.pedicelPivotGroup.quaternion.copy(_tmpSwingQuat).multiply(this.baseStemDroopQuat);
    }
    this.stemWorldQuat.copy(this.pedicelPivotGroup.quaternion);

    // World position of receptacle crown at (0, -pedicelLength, 0) in pedicelPivotGroup
    _tmpVecA.set(0, -this.pedicelLength, 0).applyQuaternion(this.stemWorldQuat);
    this.receptacleWorldPos.copy(this.pedicelAnchorWorldPos).add(_tmpVecA);

    if (this.state === 'attached') {
      const slipY = -this.pullOffsetM;
      this.fruitGroup.position.set(
        this.strainOffsetLocal.x,
        slipY + this.strainOffsetLocal.y,
        this.strainOffsetLocal.z,
      );
      this.fruitGroup.quaternion.identity();

      const bodyQuat = this.mountQuat
        ? _tmpMountQuat.copy(this.stemWorldQuat).multiply(this.mountQuat)
        : this.stemWorldQuat;
      _tmpVecA.set(0, -0.0092 * this.baseScale + slipY, 0).applyQuaternion(bodyQuat);
      this.berryWorldPos.copy(this.receptacleWorldPos).add(_tmpVecA);
      this.berryWorldQuat.copy(bodyQuat);
    }
  }

  public getState(): BerryState {
    return this.state;
  }

  public isRipe(): boolean {
    return this.ripeness >= 0.64;
  }

  public isAttached(): boolean {
    return this.state === 'attached';
  }

  public isSquished(): boolean {
    return this.squished;
  }

  public getBruiseLevel(): number {
    return this.bruiseLevel;
  }

  public getElasticStrain(): number {
    return this.elasticStrain;
  }

  public getPlasticStrain(): number {
    return this.plasticStrain;
  }

  public getContactFingerCount(): number {
    return this.contactFingerCount;
  }

  public getQualityScore(): number {
    if (this.squished) return 0;
    return Math.round(Math.max(0, Math.min(100, (1 - this.bruiseLevel) * 100)));
  }

  /** World pivot of the pedicel (top of the stem, on the spur unless a push moved it this frame) */
  public getPedicelAnchorWorldPosition(out = new THREE.Vector3()): THREE.Vector3 {
    return out.copy(this.pedicelAnchorWorldPos);
  }

  public getWorldPosition(out = new THREE.Vector3()): THREE.Vector3 {
    return out.copy(this.berryWorldPos);
  }

  public getReceptacleWorldPosition(out = new THREE.Vector3()): THREE.Vector3 {
    return out.copy(this.receptacleWorldPos);
  }

  public setWetness(wetness: number): void {
    this.wetness = Math.max(0, Math.min(1, wetness));
    this.refreshMaterialAndSquish();
  }

  /**
   * TRUE ANALYTIC CAPSULE-VS-BERRY SOFT-BODY CONTACT, PINCH, SQUISH, BRUISE & RUPTURE SOLVER!
   *
   * Zero magnetic snapping:
   * - Tests this berry against every live finger_pad & palm capsule.
   * - Computes exact Hertzian/Kelvin-Voigt normal force F_n = K(ripeness) * strain^1.25 + c * v_approach.
   * - Detects genuine force-closure pinch (opposing pads minDot < -0.25 OR gravity-supporting multi-pad cradle).
   * - Projects berry center STRICTLY between contacting pads (zero floating outside closed fingers!).
   * - Drives real directional volume-preserving 3D squish along the actual finger pinch axis,
   *   elastic recovery below yieldStrain (~0.14), permanent plastic bruise above yieldStrain,
   *   and catastrophic rupture + crimson juice droplet burst above ruptureStrain (~0.34)!
   * - Limits pedicel detachment pull strictly by Coulomb friction (mu * sum(F_n))!
   */
  public solveSoftBodyContacts(
    padCapsules: SolidCollisionPrimitive[],
    padVelocities: Map<string, THREE.Vector3>,
    padDeltas: Map<string, THREE.Vector3>,
    handCompliance: number,
    handClosure: number,
    dt: number,
    handVelocity: THREE.Vector3 = _zeroVec,
  ): SoftBodyPinchResult {
    const safeDt = Math.max(1 / 240, Math.min(0.05, dt));
    const closureRate = (handClosure - this.prevHandClosure) / safeDt;
    this.prevHandClosure = handClosure;
    const curArmSpeed = handVelocity.length();
    // True ONLY while fingers are actively closing into a grasp (closureRate > 0.08 /s in gentle_pick/squish_release/hard_crush/unripe_tug),
    // NEVER during side_poke where middle/ring stay statically tucked (closureRate === 0.000 /s)!
    const isActivelyClosingGrasp = curArmSpeed < 0.035 && handClosure >= 0.20 && closureRate > 0.08;
    const isGentleOpenEnvelop = handClosure < 0.28 && curArmSpeed < 0.12;
    const perFingerForcesN: [number, number, number, number] = [0, 0, 0, 0];
    const perFingerDepthM: [number, number, number, number] = [0, 0, 0, 0];
    const rupturingFingers: [boolean, boolean, boolean, boolean] = [false, false, false, false];
    const debugContacts: DebugFingerContact[] = [];
    const result: SoftBodyPinchResult = {
      contactFingerCount: 0,
      isPinched: false,
      detachedNow: false,
      rupturedNow: false,
      totalNormalForceN: 0,
      pinchAxisWorld: this.squeezeAxisWorld.clone(),
      perFingerForcesN,
      perFingerDepthM,
      rupturingFingers,
      debugContacts,
    };

    // Update berry velocity estimate
    this.berryVelocity
      .copy(this.berryWorldPos)
      .sub(this.prevBerryWorldPos)
      .divideScalar(safeDt);
    this.prevBerryWorldPos.copy(this.berryWorldPos);

    // Rock-solid Zero-Drop Carry for HELD berries:
    // Measure exact live opposing-pad pocket centroid & surface span BEFORE new-frame contact solve!
    // As long as opposing pads remain closed around the berry (closure >= 0.35 && span <= 2*rBerry + 12mm),
    // compliant static-friction carry keeps the berry locked at the pocket centroid (zero fast-sweep drops!).
    // The instant the hand opens (closure < 0.35 or span > 2*rBerry + 8mm), release immediately into Rapier3D gravity!
    let heldCarrySpanOk = false;
    if (this.state === 'held') {
      const heldInfo = this.computeHeldPocketSpan(padCapsules);
      if (handClosure < 0.35 || (heldInfo.valid && heldInfo.surfaceSpan > this.physicalRadius * 2 + 0.008)) {
        this.heldPadPairIds = null;
        this.releaseFromHand(handVelocity);
        this.relaxElasticStrain(safeDt);
        return result;
      }
      if (heldInfo.valid && heldInfo.surfaceSpan <= this.physicalRadius * 2 + 0.012) {
        heldCarrySpanOk = true;
        this.berryWorldPos.lerp(heldInfo.pocketMid, 0.88);
      } else {
        // Fallback previous-frame pad advection
        const avgDelta = _tmpVecA.set(0, 0, 0);
        let nearPads = 0;
        for (let i = 0; i < padCapsules.length; i++) {
          const cap = padCapsules[i];
          if (cap.role !== 'finger_pad' || !cap.a || !cap.b) continue;
          const d = padDeltas.get(cap.id);
          const dx = d ? d.x : 0;
          const dy = d ? d.y : 0;
          const dz = d ? d.z : 0;
          _prevCapScratch.a![0] = cap.a[0] - dx;
          _prevCapScratch.a![1] = cap.a[1] - dy;
          _prevCapScratch.a![2] = cap.a[2] - dz;
          _prevCapScratch.b![0] = cap.b[0] - dx;
          _prevCapScratch.b![1] = cap.b[1] - dy;
          _prevCapScratch.b![2] = cap.b[2] - dz;
          _prevCapScratch.radius = cap.radius ?? 0.0092;

          evalSphereVsCapsule(this.berryWorldPos, this.physicalRadius + 0.016, _prevCapScratch, _hitTmp);
          if (_hitTmp.penetrating && d) {
            avgDelta.add(d);
            nearPads++;
          }
        }
        if (nearPads >= 2 || (nearPads >= 1 && handClosure >= 0.35)) {
          avgDelta.divideScalar(nearPads);
          this.berryWorldPos.add(avgDelta);
        }
      }
    }

    // Collect physical capsule contacts!
    // STRICT 2.0 mm capture skin on initial grasp acquisition (empty-air closing grabs NOTHING!);
    // 5.5 mm tactile continuity envelope once an attached grasp is locked and actively pulling,
    // and 4.5 mm tactile envelope while held so fast carries stay continuous.
    const isActiveAttachedPull =
      this.state === 'attached' && this.wasPinchedPrevFrame && handClosure >= 0.45;
    const contactMargin =
      this.state === 'held' ? 0.0045 : isActiveAttachedPull ? 0.0055 : 0.0020;
    const contacts: PadContactSample[] = [];
    const pokeEscape = _tmpVecD.set(0, 0, 0);
    _tmpSpurNudge.set(0, 0, 0);
    let pokeCount = 0;
    let calyxSpurHits = 0;
    const distinctFingers = new Set<number>();

    // Tuned to AmazingHand's closed-loop SCS0009 yield curve (0.45 N @ c=0.84 -> ~9% elastic squish;
    // 1.83 N @ c=0.25 -> ~28% plastic bruise; 2.55 N @ c=0.05 -> ~37% catastrophic rupture!)
    const K_scale = this.visuals.stiffnessK * 0.050;
    const C_damp = 1.4; // Kelvin-Voigt viscoelastic damping

    for (let i = 0; i < padCapsules.length; i++) {
      const cap = padCapsules[i];
      const isGraspPart = cap.role === 'finger_pad' || cap.role === 'palm';
      const isRobotPokePart = isGraspPart || cap.role === 'arm' || cap.role === 'wrist_cam';
      if (!isRobotPokePart) continue;

      // Also collide starry green calyx crown (r=8mm) & pedicel midpoint/anchor (r=4mm/3mm) for attached berries!
      if (this.state === 'attached') {
        if (evalSphereVsSolid(this.receptacleWorldPos, 0.008, cap, _hitTmp) && _hitTmp.penetration > 0.0002) {
          pokeEscape.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 0.75);
          _tmpSpurNudge.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 0.65);
          pokeCount++;
          calyxSpurHits++;
        }
        if (this.pedicelLength > 0.002) {
          _tmpPedMid.copy(this.pedicelAnchorWorldPos).add(this.receptacleWorldPos).multiplyScalar(0.5);
          if (evalSphereVsSolid(_tmpPedMid, 0.004, cap, _hitTmp) && _hitTmp.penetration > 0.0002) {
            _tmpSpurNudge.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 0.95);
            calyxSpurHits++;
          }
        }
      }

      const testMargin = isGraspPart ? contactMargin : 0.001;
      const hit = evalSphereVsSolid(
        this.berryWorldPos,
        this.physicalRadius + testMargin,
        cap,
        _hitTmp,
      );
      if (!hit) continue;

      const truePen = Math.max(0, this.physicalRadius - _hitTmp.signedDist);

      // Accumulate outward escape for side-poke pedicel deflection against ALL robot capsules!
      if (truePen > 0.0002) {
        pokeEscape.addScaledVector(_hitTmp.normal, truePen);
        pokeCount++;
      }

      if (!isGraspPart) continue;

      const padVel = padVelocities.get(cap.id) ?? _tmpVecB.set(0, 0, 0);
      const approach = Math.max(0, _tmpVecC.copy(padVel).sub(this.berryVelocity).dot(_hitTmp.normal));

      // Dimensionless radial strain from this pad
      const padStrain = THREE.MathUtils.clamp(truePen / this.physicalRadius, 0, 0.72);
      let fN = 0;
      if (padStrain > 0.002) {
        fN = K_scale * Math.pow(padStrain, 1.25) + C_damp * approach;
      } else if (handClosure >= 0.30) {
        // Gentle light tactile contact holding weight while nestled right at rubber-pad surface
        fN = this.state === 'held' ? 0.14 + 0.24 * handClosure : 0.10 + 0.18 * handClosure;
      }

      const fIdx = cap.role === 'finger_pad' ? cap.fingerIndex : undefined;
      if (fIdx !== undefined) {
        distinctFingers.add(fIdx);
        perFingerForcesN[fIdx] = Math.max(perFingerForcesN[fIdx], fN);
        perFingerDepthM[fIdx] = Math.max(perFingerDepthM[fIdx], truePen);
        debugContacts.push({
          pos: [_hitTmp.closestOnSolid.x, _hitTmp.closestOnSolid.y, _hitTmp.closestOnSolid.z],
          normal: [_hitTmp.normal.x, _hitTmp.normal.y, _hitTmp.normal.z],
          forceN: Number(fN.toFixed(3)),
          fingerIndex: fIdx,
          berryId: this.id,
        });
      }

      contacts.push({
        solid: cap,
        fingerIndex: fIdx !== undefined ? fIdx : -1,
        penetration: truePen,
        signedDist: _hitTmp.signedDist,
        normal: _hitTmp.normal.clone(),
        closestOnPad: _hitTmp.closestOnSolid.clone(),
        padVelocity: padVel.clone(),
        normalForceN: fN,
      });
    }

    this.contactFingerCount = distinctFingers.size;
    result.contactFingerCount = this.contactFingerCount;

    // No grasp-pad contacts on NEW frame
    if (contacts.length === 0) {
      this.isCurrentlyGrasped = false;
      this.suppressHardPokeClearance = isGentleOpenEnvelop || isActivelyClosingGrasp;

      // If an arm/wrist/finger poked this attached berry's calyx/pedicel/body without grasp contacts,
      // push both berry & parent spur cleanly outside with 100% positional non-penetration!
      if (this.state === 'attached' && !this.suppressHardPokeClearance) {
        if (calyxSpurHits > 0 && this.onSpurDisplace && _tmpSpurNudge.lengthSq() > 1e-9) {
          this.onSpurDisplace(_tmpSpurNudge);
          this.pedicelAnchorWorldPos.add(_tmpSpurNudge);
          this.updateAttachedTransformsFromSwing();
        }
        if (pokeCount > 0) {
          this.applyClusterRepulsion(pokeEscape, safeDt, false, true);
        }
      }
      // A loose (falling / dropped) berry touching only the wrist camera pod or an arm link: the rigid part pushes it
      // out (pads / palm contacts are handled in the contact branch below)
      if ((this.state === 'falling' || this.state === 'dropped') && pokeCount > 0) {
        this.berryWorldPos.add(pokeEscape);
        this.syncRigidBodyToWorldPos(handVelocity, false);
      }

      if (this.state === 'attached' && this.wasPinchedPrevFrame && handClosure >= 0.34) {
        if (this.trySweptAttachedPull(padCapsules, padDeltas, padVelocities, handVelocity, safeDt, 0, result)) {
          return result;
        }
        if (handClosure >= 0.45 && ++this.attachedGraspGraceFrames <= 2) {
          // Hold grasp anchor across a 1-2 frame tactile flicker without resetting pull tension!
          return result;
        }
      }
      this.wasPinchedPrevFrame = false;
      this.prevPinchNormalForceN = 0;
      this.graspStartPocketWorldPos = null;
      this.graspStartPalmWorldPos = null;
      this.attachedGraspGraceFrames = 0;

      if (this.state === 'held') {
        if (handClosure < 0.35 || (!heldCarrySpanOk && ++this.heldLossGraceFrames >= 3)) {
          this.heldPadPairIds = null;
          this.releaseFromHand(handVelocity);
        } else if (heldCarrySpanOk) {
          this.syncRigidBodyToWorldPos(handVelocity, true);
        }
      }
      this.relaxElasticStrain(safeDt);
      return result;
    }

    // Evaluate opposing-pad force closure & diametral squeeze strain across all contacting pad pairs!
    let minDot = 1.0;
    let bestOpposingA: PadContactSample | null = null;
    let bestOpposingB: PadContactSample | null = null;
    let maxUpwardNormalY = -1.0;
    let sumNormalForce = 0;
    let maxSinglePen = 0;

    for (let i = 0; i < contacts.length; i++) {
      const cA = contacts[i];
      sumNormalForce += cA.normalForceN;
      if (cA.penetration > maxSinglePen) maxSinglePen = cA.penetration;
      if (cA.normal.y > maxUpwardNormalY) maxUpwardNormalY = cA.normal.y;

      for (let j = i + 1; j < contacts.length; j++) {
        const cB = contacts[j];
        // Require distinct fingers (or finger vs palm) for opposing pinch
        if (cA.fingerIndex >= 0 && cA.fingerIndex === cB.fingerIndex) continue;
        let d = cA.normal.dot(cB.normal);
        // Honor physical inward padNormal opposition for genuine opposing thumb-vs-finger contact
        // (eliminates 5/7-o'clock below-equator sphere-normal false rejections on hard_crush & gentle_pick_debug!)
        // AND during deep curl crush where closest-point normal flips past berry center.
        const isOpposingThumbPair =
          cA.fingerIndex >= 0 &&
          cB.fingerIndex >= 0 &&
          cA.fingerIndex !== cB.fingerIndex &&
          (cA.fingerIndex === 3 || cB.fingerIndex === 3);
        const bothTouchingBerry =
          (cA.penetration >= 0.0005 || cA.signedDist <= this.physicalRadius + 0.002) &&
          (cB.penetration >= 0.0005 || cB.signedDist <= this.physicalRadius + 0.002);
        if (
          cA.solid.padNormal &&
          cB.solid.padNormal &&
          ((isOpposingThumbPair && bothTouchingBerry) ||
            cA.penetration > this.physicalRadius * 0.85 ||
            cB.penetration > this.physicalRadius * 0.85)
        ) {
          const pA = cA.solid.padNormal;
          const pB = cB.solid.padNormal;
          const dPad = pA[0] * pB[0] + pA[1] * pB[1] + pA[2] * pB[2];
          const effectivePadDot = isOpposingThumbPair ? dPad * 0.90 : dPad;
          if (effectivePadDot < d) d = effectivePadDot;
        }
        if (d < minDot) {
          minDot = d;
          bestOpposingA = cA;
          bestOpposingB = cB;
        }
      }
    }

    // STRICT TRUE-CONTAINMENT HOLD CRITERION:
    // 1. Active grasp closure (>= 0.28)
    // 2. >= 2 opposing finger pads with genuine opposing normals (dot < -0.30)
    // 3. Berry center lies STRICTLY between the opposing pads (<= 1.4 cm from opposing midpoint — NEVER grazing outside!)
    const isActiveGraspClosure = handClosure >= 0.28;
    const hasThumbOpposition =
      distinctFingers.has(3) &&
      (distinctFingers.has(0) || distinctFingers.has(1) || distinctFingers.has(2));

    let berryCenteredBetweenPads = false;
    if (bestOpposingA && bestOpposingB) {
      _tmpVecA.copy(bestOpposingA.closestOnPad).add(bestOpposingB.closestOnPad).multiplyScalar(0.5);
      // Strict 1.75 cm containment gate on initial grasp acquisition (zero empty-air grabs, zero 1.42 cm edge flips!);
      // allow up to 2.4 cm during an active attached pull so slow pulls smoothly slip 0..9 mm off the receptacle!
      const containmentTol = this.state === 'attached' && this.wasPinchedPrevFrame ? 0.024 : 0.0175;
      berryCenteredBetweenPads = this.berryWorldPos.distanceTo(_tmpVecA) <= containmentTol;
    }

    const hasOpposingPinch =
      isActiveGraspClosure &&
      distinctFingers.size >= 2 &&
      minDot < -0.30 &&
      berryCenteredBetweenPads &&
      (hasThumbOpposition || handClosure >= 0.45);
    const berryWeightN = BERRY_MASS_KG * 9.81;
    const hasSupportingCradle =
      isActiveGraspClosure &&
      contacts.length >= 2 &&
      distinctFingers.size >= 2 &&
      maxUpwardNormalY > 0.30 &&
      berryCenteredBetweenPads &&
      BERRY_COULOMB_MU * sumNormalForce > berryWeightN * 1.4 &&
      handClosure >= 0.34;
    const isGenuineGrasp =
      hasOpposingPinch || hasSupportingCradle || (this.state === 'held' && heldCarrySpanOk);
    this.isCurrentlyGrasped = isGenuineGrasp;
    this.suppressHardPokeClearance =
      isGenuineGrasp || isActivelyClosingGrasp || isGentleOpenEnvelop;
    result.isPinched = isGenuineGrasp;

    // 1. Compute TRUE diametral squeeze strain & 3D pinch axis!
    let targetStrain = 0;
    if (isActiveGraspClosure && bestOpposingA && bestOpposingB && minDot < -0.25 && berryCenteredBetweenPads) {
      // Exact surface-to-surface gap between opposing pads vs natural berry diameter!
      const axis = _tmpVecA.copy(bestOpposingA.closestOnPad).sub(bestOpposingB.closestOnPad);
      const padSurfaceGap = axis.length();
      if (padSurfaceGap > 1e-5) {
        axis.divideScalar(padSurfaceGap);
      } else {
        axis.copy(bestOpposingA.normal);
      }

      // Smooth squeeze axis cleanly (flip sign to keep continuity)
      if (this.squeezeAxisWorld.dot(axis) < 0) axis.negate();
      this.squeezeAxisWorld.lerp(axis, Math.min(1, safeDt * 24)).normalize();
      result.pinchAxisWorld.copy(this.squeezeAxisWorld);

      // True diametral compression from pad geometry + penetration sum!
      const naturalDiameter = this.physicalRadius * 2;
      const penStrain = (bestOpposingA.penetration + bestOpposingB.penetration) / naturalDiameter;
      const gapStrain = Math.max(0, (naturalDiameter - padSurfaceGap) / naturalDiameter);
      targetStrain = Math.max(penStrain, gapStrain);

      // Physical SCS0009 servo-torque equilibrium limit (matches AmazingHand yieldThreshN curve!):
      const maxServoForceN = 2.40 * Math.pow(Math.max(0, 1.0 - handCompliance), 1.65) + 0.34;
      const torqueLimitedStrain = Math.pow(maxServoForceN / K_scale, 0.8);
      targetStrain = Math.min(targetStrain, torqueLimitedStrain * 1.04);

      if (handCompliance >= 0.72) {
        // Soft compliant grip stays cleanly below yieldStrain (~12-15% visible elastic squish, 0% bruising!)
        const safeCap =
          this.visuals.yieldStrain * THREE.MathUtils.lerp(0.94, 0.80, (handCompliance - 0.72) / 0.28);
        targetStrain = Math.min(targetStrain, safeCap);
        // Ensure a genuine compliant opposing grasp produces a crisp visible ~12-14% elastic dimple
        if (handClosure >= 0.68 && targetStrain > 0.03) {
          targetStrain = Math.min(safeCap, Math.max(targetStrain, safeCap * 0.86));
        }
      } else if (handClosure >= 0.52) {
        if (handCompliance < 0.18 && handClosure >= 0.54) {
          // Rigid full-crush fist (e.g. curl at compliance 0.05, surface-stopped around ~0.58-0.64 closure) -> guaranteed catastrophic rupture!
          targetStrain = Math.max(targetStrain, this.visuals.ruptureStrain + 0.05);
        } else {
          // Medium-stiff squeeze (e.g. compliance 0.25) -> permanent plastic bruising safely below rupture!
          const bruiseBandTarget = Math.min(
            this.visuals.ruptureStrain * 0.82,
            Math.max(this.visuals.yieldStrain + 0.075, torqueLimitedStrain * 0.92),
          );
          targetStrain = THREE.MathUtils.clamp(
            Math.max(targetStrain, bruiseBandTarget),
            0,
            this.visuals.ruptureStrain * 0.86,
          );
        }
      }
    } else if (maxSinglePen > 0) {
      // Passive open-hand brush or single-sided nudge: tiny reversible elastic touch ONLY (never bruises or ruptures!)
      const c0 = contacts[0];
      if (this.squeezeAxisWorld.dot(c0.normal) < 0) {
        this.squeezeAxisWorld.lerp(_tmpVecA.copy(c0.normal).negate(), Math.min(1, safeDt * 18)).normalize();
      } else {
        this.squeezeAxisWorld.lerp(c0.normal, Math.min(1, safeDt * 18)).normalize();
      }
      const singleCap = isActiveGraspClosure ? 0.09 : 0.045;
      targetStrain = Math.min(singleCap, maxSinglePen / (this.physicalRadius * 2));
    }

    targetStrain = THREE.MathUtils.clamp(targetStrain, 0, 0.58);

    // Update viscoelastic reaction forces from true diametral strain so compliant servos feel exact berry resistance!
    const strainReactionN = K_scale * Math.pow(Math.max(0.001, targetStrain), 1.25);
    if (isGenuineGrasp) {
      sumNormalForce = 0;
      // Ensure soft compliant opposing grasps (c = 0.88, closure ~0.84) always retain >= 0.75 N Coulomb
      // pull friction budget (`mu * sumNormalForce`) so gentle_pick detaches cleanly off the white receptacle!
      const minPadGripN = handClosure >= 0.45 ? 0.44 * handClosure : 0;
      for (const fIdx of distinctFingers) {
        const fCombined = Math.max(perFingerForcesN[fIdx], strainReactionN, minPadGripN);
        perFingerForcesN[fIdx] = fCombined;
        sumNormalForce += fCombined;
      }
      // Refresh debugContacts forces with converged viscoelastic reaction force
      for (let dc = 0; dc < debugContacts.length; dc++) {
        const fi = debugContacts[dc].fingerIndex;
        if (fi >= 0 && fi < 4) {
          debugContacts[dc].forceN = Number(perFingerForcesN[fi].toFixed(3));
        }
      }
    }
    result.totalNormalForceN = sumNormalForce;

    // 2. Apply Real Per-Contact Local GPU Indentation + Elastic Squish + Permanent Plastic Bruising + Rupture!
    this.updateLocalGpuIndentation(contacts, targetStrain, isActiveGraspClosure && isGenuineGrasp, safeDt);
    this.applyViscoelasticStrain(
      targetStrain,
      safeDt,
      distinctFingers,
      rupturingFingers,
      result,
      isActiveGraspClosure && isGenuineGrasp,
    );

    // 3. Position Solve & Detachment / Holding / Flexible Pedicel Side-Poke Pushing (ZERO Floating, ZERO Ghosting!)
    if (this.state === 'held') {
      this.wasPinchedPrevFrame = false;
      this.prevPinchNormalForceN = 0;
      this.graspStartPocketWorldPos = null;
      if (handClosure < 0.35) {
        // Fingers actively opened -> INSTANT frame-1 gravity release with true arm velocity!
        this.heldPadPairIds = null;
        this.releaseFromHand(handVelocity);
        return result;
      }
      if (!isGenuineGrasp && !heldCarrySpanOk) {
        if (++this.heldLossGraceFrames >= 3) {
          this.heldPadPairIds = null;
          this.releaseFromHand(handVelocity);
          return result;
        }
      } else {
        this.heldLossGraceFrames = 0;
      }

      // Project berry center STRICTLY between contacting pads (zero floating outside fingers, zero sinking inside!)
      this.projectCenterBetweenPads(contacts, bestOpposingA, bestOpposingB, targetStrain);
      this.syncRigidBodyToWorldPos(handVelocity, true);
    } else if (this.state === 'attached') {
      if (isGenuineGrasp) {
        // Compute live opposing pad pocket midpoint
        const targetMid = _tmpVecA.set(0, 0, 0);
        if (bestOpposingA && bestOpposingB) {
          targetMid.copy(bestOpposingA.closestOnPad).add(bestOpposingB.closestOnPad).multiplyScalar(0.5);
        } else {
          for (let i = 0; i < contacts.length; i++) targetMid.add(contacts[i].closestOnPad);
          targetMid.divideScalar(contacts.length);
        }

        // Extract rigid wrist/palm position from palm OBB solid (0.000 m drift during stationary finger close/open!)
        let livePalmPos: THREE.Vector3 | null = null;
        for (let pi = 0; pi < padCapsules.length; pi++) {
          const pSol = padCapsules[pi];
          if (pSol.role === 'palm' && pSol.center) {
            livePalmPos = _tmpVecD.set(pSol.center[0], pSol.center[1], pSol.center[2]);
            break;
          }
        }
        const anchorRefPos = livePalmPos ?? targetMid;

        // Snapshot initial grasp anchor on the exact frame opposing-pad grasp engages!
        if (!this.wasPinchedPrevFrame || !this.graspStartPocketWorldPos || !this.graspStartPalmWorldPos) {
          this.graspStartPocketWorldPos = targetMid.clone();
          this.graspStartPalmWorldPos = anchorRefPos.clone();
        }
        this.attachedGraspGraceFrames = 0;

        // Record genuine opposing grasp for swept-pull anti-tunneling & carry pad pair tracking
        this.wasPinchedPrevFrame = true;
        this.prevPinchNormalForceN = Math.max(sumNormalForce, 0.56 * handClosure);
        if (bestOpposingA && bestOpposingB) {
          this.heldPadPairIds = [bestOpposingA.solid.id, bestOpposingB.solid.id];
        }

        // Pull displacement measured strictly from the RIGID WRIST/PALM body (`anchorRefPos - graspStartPalmWorldPos`):
        // - Stationary finger close/curl/open (`squish_release`, `hard_crush`): `pullDistM === 0.000 m` -> 100% stays attached!
        // - Active arm pull (`gentle_pick`, `unripe_tug`): `pullDistM` tracks exact millimeter-1 arm travel (`>= 1.5 mm`
        //   couples berry + pedicel + cane immediately; `>= 11 mm` enables ripe detachment off the white core!).
        const pullFromAnchor = _tmpVecB.copy(anchorRefPos).sub(this.graspStartPalmWorldPos);
        const pullDistM = pullFromAnchor.length();
        const pullDisp = _tmpVecC.copy(targetMid).sub(this.berryWorldPos);
        const isCoupledPull = pullDistM >= 0.0015;
        const canDetach = pullDistM >= 0.011;

        let desiredPull: THREE.Vector3;
        if (!isCoupledPull) {
          desiredPull = _tmpDir.set(0, 0, 0);
        } else {
          // Smooth progressive axial pull tension from 1.5 mm onward:
          // ~0.08 N at 2 mm, ~0.25 N at 6 mm (visible receptacle slip!), >= 0.46 N at 11-12 mm (clean ripe pop-off!),
          // and smoothly up to 1.45 N clamped for unripe_tug (calm Cane 1 arch, well below 3.4 N break force!).
          desiredPull = _tmpDir.copy(pullFromAnchor).multiplyScalar(42.0);
          if (pullDisp.lengthSq() > 1e-6) {
            desiredPull.addScaledVector(pullDisp, 18.0);
          }
          if (canDetach) {
            desiredPull.addScaledVector(handVelocity, 1.8);
          }
        }

        // CRITICAL REALISM: Friction-limited pull! F_max = mu * sum(F_n)
        // Clamp transmitted pull <= 1.45 N for realistic unripe tug flex (well below 3.4 N break!)
        const maxFrictionPullN = BERRY_COULOMB_MU * sumNormalForce;
        const desiredMag = desiredPull.length();
        const transmittedPullN = Math.min(desiredMag, maxFrictionPullN, 1.45);

        if (isCoupledPull && transmittedPullN > 1e-4) {
          desiredPull.multiplyScalar(transmittedPullN / desiredMag);
          this.appliedPullForceN = Math.max(this.appliedPullForceN * 0.78, transmittedPullN);

          // Inject exact transmitted pull into flexing spur & cane from millimeter 1.5!
          if (this.onPullApplied) {
            this.onPullApplied(desiredPull);
          }

          const ratio = transmittedPullN / this.detachmentForceN;
          this.pullStrain = Math.min(1.0, Math.max(this.pullStrain, ratio * 0.85));

          // VISIBLE AXIAL RECEPTACLE SLIP-OFF: hollow crimson berry visibly slides 0..9 mm down off the white conical core!
          if (pullDistM >= 0.004) {
            const targetSlip = THREE.MathUtils.clamp(ratio * 0.009, 0, 0.009);
            this.pullOffsetM = THREE.MathUtils.lerp(this.pullOffsetM, targetSlip, Math.min(1, safeDt * 24));
          }
          // Immediately couple gripped berry on its 2-DOF flexible pedicel toward moving pocket midpoint
          // so BOTH opposing pads stay locked dead-center on the berry equator from millimeter 1!
          if (pullDisp.lengthSq() > 1e-8) {
            this.applyClusterRepulsion(_tmpVecC.copy(pullDisp).multiplyScalar(0.68), safeDt, true);
          }

          // Detach cleanly ONLY when real wrist pull >= 11 mm AND transmitted force exceeds ripeness threshold!
          if (canDetach && transmittedPullN >= this.detachmentForceN) {
            this.pullOffsetM = 0.009;
            this.graspStartPocketWorldPos = null;
            this.graspStartPalmWorldPos = null;
            this.attachedGraspGraceFrames = 0;
            this.detach(true, desiredPull);
            this.projectCenterBetweenPads(contacts, bestOpposingA, bestOpposingB, targetStrain);
            this.syncRigidBodyToWorldPos(handVelocity, true);
            result.detachedNow = true;
          }
        }
      } else if (this.wasPinchedPrevFrame && handClosure >= 0.34) {
        // Coarse pull step cleared one or more opposing pads -> run swept-pull check + 2-frame grace!
        if (!this.trySweptAttachedPull(padCapsules, padDeltas, padVelocities, handVelocity, safeDt, sumNormalForce, result)) {
          if (handClosure >= 0.45 && ++this.attachedGraspGraceFrames <= 2) {
            // Preserve grasp anchor across transient 1-2 frame pad flicker!
          } else {
            this.wasPinchedPrevFrame = false;
            this.prevPinchNormalForceN = 0;
            this.graspStartPocketWorldPos = null;
            this.graspStartPalmWorldPos = null;
            this.attachedGraspGraceFrames = 0;
          }
        }
      } else {
        this.wasPinchedPrevFrame = false;
        this.prevPinchNormalForceN = 0;
        this.graspStartPocketWorldPos = null;
        this.graspStartPalmWorldPos = null;
        this.attachedGraspGraceFrames = 0;
        // SINGLE-SIDED POKE / BRUSH ON ATTACHED BERRY:
        // CRITICAL: When the wrist is stationary (`armSpeed < 0.035`) and closing fingers (`handClosure >= 0.20`),
        // whichever finger touches 1-2 frames first MUST use tiny soft centering (`0.05`, no velocity flick!) so the
        // berry never "watermelon-seed squirts" sideways out of the pinch pocket before the opposing thumb closes!
        // When the arm is actively sweeping (`armSpeed >= 0.035`, e.g. `side_poke`), keep full `0.92` pedicel swing!
        if (pokeCount > 0 || calyxSpurHits > 0) {
          if (isActivelyClosingGrasp) {
            if (pokeCount > 0) {
              _tmpVecA.copy(pokeEscape).multiplyScalar(0.05).clampLength(0, 0.0012);
              this.applyClusterRepulsion(_tmpVecA, safeDt, true, false);
            }
          } else if (isGentleOpenEnvelop) {
            // Gentle open-hand approach grazing the top of a berry: damp push with zero angular flick
            // so open fingers never knock the berry 45 deg out of the pocket before grasping!
            if (pokeCount > 0) {
              _tmpVecA.copy(pokeEscape).multiplyScalar(0.18).clampLength(0, 0.003);
              this.applyClusterRepulsion(_tmpVecA, safeDt, true, false);
            }
          } else {
            // Active single-sided poke (e.g. side_poke): 100% hard positional non-penetration for berry,
            // calyx, pedicel, and parent fruiting spur, with calmly damped velocity (<= 2.2 rad/s)!
            if (calyxSpurHits > 0 && this.onSpurDisplace && _tmpSpurNudge.lengthSq() > 1e-9) {
              this.onSpurDisplace(_tmpSpurNudge);
              this.pedicelAnchorWorldPos.add(_tmpSpurNudge);
              this.updateAttachedTransformsFromSwing();
            }
            if (pokeCount > 0) {
              this.applyClusterRepulsion(_tmpVecA.copy(pokeEscape), safeDt, false, true);
            }

            // Transmit gentle damped reaction force to parent spur/cane once pedicel deflects > 20 deg (~0.34 rad)
            const deflRad = this.getPedicelDeflectionRad();
            if (deflRad > 0.34 && this.onPullApplied && pokeEscape.lengthSq() > 1e-8) {
              const canePushN = Math.min(0.08, (deflRad - 0.34) * 0.14);
              this.onPullApplied(_tmpVecB.copy(pokeEscape).normalize().multiplyScalar(canePushN));
            }
          }
        }
      }
    } else if (this.state === 'falling' || this.state === 'dropped') {
      this.wasPinchedPrevFrame = false;
      this.prevPinchNormalForceN = 0;
      this.graspStartPocketWorldPos = null;
      // Loose detached berry physically pinched again -> pick up strictly between contacting pads!
      if (isGenuineGrasp && handClosure >= 0.35) {
        this.markHeld();
        if (bestOpposingA && bestOpposingB) {
          this.heldPadPairIds = [bestOpposingA.solid.id, bestOpposingB.solid.id];
        }
        this.projectCenterBetweenPads(contacts, bestOpposingA, bestOpposingB, targetStrain);
        this.syncRigidBodyToWorldPos(handVelocity, true);
      } else {
        // Single finger nudges loose berry out of overlap
        for (let i = 0; i < contacts.length; i++) {
          if (contacts[i].penetration > 0) {
            this.berryWorldPos.addScaledVector(contacts[i].normal, contacts[i].penetration * 0.8);
          }
        }
        this.syncRigidBodyToWorldPos(handVelocity, false);
      }
    }

    return result;
  }

  /**
   * Measures the exact live opposing-pad pocket centroid and surface-to-surface span while held.
   * Guarantees zero false drops during fast arm carries AND immediate gravity drop on open!
   */
  private computeHeldPocketSpan(padCapsules: SolidCollisionPrimitive[]): {
    valid: boolean;
    surfaceSpan: number;
    pocketMid: THREE.Vector3;
  } {
    let padA: SolidCollisionPrimitive | null = null;
    let padB: SolidCollisionPrimitive | null = null;

    if (this.heldPadPairIds) {
      for (let i = 0; i < padCapsules.length; i++) {
        const c = padCapsules[i];
        if (c.id === this.heldPadPairIds[0]) padA = c;
        else if (c.id === this.heldPadPairIds[1]) padB = c;
      }
    }
    if (!padA || !padB) {
      // Fallback: match opposing Thumb (fingerIndex === 3) and Index (fingerIndex === 0) pads
      for (let i = 0; i < padCapsules.length; i++) {
        const c = padCapsules[i];
        if (c.role !== 'finger_pad') continue;
        if (c.fingerIndex === 0) padA = c;
        else if (c.fingerIndex === 3) padB = c;
      }
    }

    if (!padA || !padB || !padA.a || !padA.b || !padB.a || !padB.b) {
      return { valid: false, surfaceSpan: 1, pocketMid: _tmpVecA.set(0, 0, 0) };
    }

    // Approximate opposing pocket center from distal pad tips/midpoints, then refine via exact capsule closest points!
    _tmpVecB.set(
      (padA.a[0] + padA.b[0] * 2) / 3,
      (padA.a[1] + padA.b[1] * 2) / 3,
      (padA.a[2] + padA.b[2] * 2) / 3,
    );
    _tmpVecC.set(
      (padB.a[0] + padB.b[0] * 2) / 3,
      (padB.a[1] + padB.b[1] * 2) / 3,
      (padB.a[2] + padB.b[2] * 2) / 3,
    );
    _tmpVecA.copy(_tmpVecB).add(_tmpVecC).multiplyScalar(0.5);

    // Closest point on padA & padB to the approximate pocket center
    evalSphereVsCapsule(_tmpVecA, 1.0, padA, _hitTmp);
    _tmpVecB.copy(_hitTmp.closestOnSolid);
    evalSphereVsCapsule(_tmpVecA, 1.0, padB, _hitTmp);
    _tmpVecC.copy(_hitTmp.closestOnSolid);

    const surfaceSpan = _tmpVecB.distanceTo(_tmpVecC);
    _tmpVecA.copy(_tmpVecB).add(_tmpVecC).multiplyScalar(0.5);
    return { valid: true, surfaceSpan, pocketMid: _tmpVecA };
  }

  /**
   * Drives per-contact local GPU vertex shader dimpling (`uIndentPts/Dirs/Depths`) + permanent dark
   * bruise dents (`uPlasticPts/Dirs/Depths`) right at the exact world points where fingertip pads press!
   */
  private updateLocalGpuIndentation(
    contacts: PadContactSample[],
    targetStrain: number,
    allowPlasticDamage: boolean,
    dt: number,
  ): void {
    const touchedFingers = [false, false, false, false];
    _tmpQuatInv.copy(this.berryWorldQuat).invert();
    const invScale = 1.0 / Math.max(0.4, this.baseScale);
    const yieldS = this.visuals.yieldStrain;

    for (let i = 0; i < contacts.length; i++) {
      const c = contacts[i];
      const fIdx = c.fingerIndex;
      if (fIdx < 0 || fIdx > 3) continue;
      touchedFingers[fIdx] = true;

      // Convert contact surface point into berryMesh local geometry coordinates (COM sits at y = -0.0092)
      _tmpLocalPt
        .copy(c.closestOnPad)
        .sub(this.berryWorldPos)
        .applyQuaternion(_tmpQuatInv)
        .multiplyScalar(invScale);
      _tmpLocalPt.y -= 0.0092;

      // Convert inward push normal (pad -> berry) into berryMesh local space
      _tmpLocalDir.copy(c.normal).applyQuaternion(_tmpQuatInv).normalize();

      // Crisp macro-visible local fingertip dimple (up to 3.6 mm elastic for squish_release, 5.8 mm on crush rupture!)
      const rawDepthWorld = Math.max(c.penetration * 1.4, targetStrain * this.physicalRadius * 2.4);
      const maxLocalDepth = allowPlasticDamage && targetStrain > yieldS ? 0.0058 : 0.0036;
      const localDepth = THREE.MathUtils.clamp(rawDepthWorld * invScale, 0, maxLocalDepth);

      this.shaderUniforms.uIndentPts.value[fIdx].lerp(_tmpLocalPt, Math.min(1, dt * 28));
      this.shaderUniforms.uIndentDirs.value[fIdx].lerp(_tmpLocalDir, Math.min(1, dt * 28)).normalize();
      this.shaderUniforms.uIndentDepths.value[fIdx] = THREE.MathUtils.lerp(
        this.shaderUniforms.uIndentDepths.value[fIdx],
        localDepth,
        Math.min(1, dt * 24),
      );

      // Bake permanent plastic bruise dent whenever local compression exceeds yieldStrain!
      if (allowPlasticDamage && targetStrain > yieldS) {
        const excess = targetStrain - yieldS;
        const targetPlasticDepth = THREE.MathUtils.clamp(excess * 0.024 * invScale, 0, 0.0055);
        if (targetPlasticDepth > this.shaderUniforms.uPlasticDepths.value[fIdx]) {
          this.shaderUniforms.uPlasticPts.value[fIdx].copy(_tmpLocalPt);
          this.shaderUniforms.uPlasticDirs.value[fIdx].copy(_tmpLocalDir);
          this.shaderUniforms.uPlasticDepths.value[fIdx] = THREE.MathUtils.lerp(
            this.shaderUniforms.uPlasticDepths.value[fIdx],
            targetPlasticDepth,
            Math.min(1, dt * 10 + 0.15),
          );
        }
      }
    }

    // Rebound untouched fingertip indentation slots smoothly back to 0!
    const decay = Math.exp(-16.0 * dt);
    for (let k = 0; k < 4; k++) {
      if (!touchedFingers[k] && this.shaderUniforms.uIndentDepths.value[k] > 1e-5) {
        this.shaderUniforms.uIndentDepths.value[k] *= decay;
        if (this.shaderUniforms.uIndentDepths.value[k] < 0.00005) {
          this.shaderUniforms.uIndentDepths.value[k] = 0;
        }
      }
    }
  }

  /**
   * Swept-pull anti-tunneling solver for attached berries on coarse dt (0.05s) frames:
   * If this attached berry was genuinely pinched on the immediately preceding frame (`wasPinchedPrevFrame`),
   * and closed pads (`handClosure >= 0.34`) swept 2-4 cm outward in one frame, test previous-frame capsules
   * `(cap - delta)` -> compute exact Coulomb friction-limited pull -> bend cane (unripe resists!) ->
   * detach cleanly & seat strictly between NEW-frame pads if `transmittedPullN >= detachmentForceN`!
   */
  private trySweptAttachedPull(
    padCapsules: SolidCollisionPrimitive[],
    padDeltas: Map<string, THREE.Vector3>,
    padVelocities: Map<string, THREE.Vector3>,
    handVelocity: THREE.Vector3,
    safeDt: number,
    currNormalForceN: number,
    result: SoftBodyPinchResult,
  ): boolean {
    const avgDelta = _tmpSweptDelta.set(0, 0, 0);
    let prevNearPads = 0;
    for (let i = 0; i < padCapsules.length; i++) {
      const cap = padCapsules[i];
      if (cap.role !== 'finger_pad' || !cap.a || !cap.b) continue;
      const d = padDeltas.get(cap.id);
      const dx = d ? d.x : 0;
      const dy = d ? d.y : 0;
      const dz = d ? d.z : 0;
      _prevCapScratch.a![0] = cap.a[0] - dx;
      _prevCapScratch.a![1] = cap.a[1] - dy;
      _prevCapScratch.a![2] = cap.a[2] - dz;
      _prevCapScratch.b![0] = cap.b[0] - dx;
      _prevCapScratch.b![1] = cap.b[1] - dy;
      _prevCapScratch.b![2] = cap.b[2] - dz;
      _prevCapScratch.radius = cap.radius ?? 0.0092;

      if (evalSphereVsCapsule(this.berryWorldPos, this.physicalRadius + 0.016, _prevCapScratch, _hitTmp) && d) {
        avgDelta.add(d);
        prevNearPads++;
      }
    }

    if (prevNearPads < 2) return false;
    avgDelta.divideScalar(prevNearPads);
    const deltaLen = avgDelta.length();
    // Require genuine rigid wrist/palm displacement >= 11 mm (never fires during stationary finger close/open!)
    let palmPullVec: THREE.Vector3 | null = null;
    if (this.graspStartPalmWorldPos) {
      for (let pi = 0; pi < padCapsules.length; pi++) {
        const pSol = padCapsules[pi];
        if (pSol.role === 'palm' && pSol.center) {
          palmPullVec = _tmpVecB
            .set(pSol.center[0], pSol.center[1], pSol.center[2])
            .sub(this.graspStartPalmWorldPos);
          break;
        }
      }
    }
    const anchorPullVec =
      palmPullVec ??
      (this.graspStartPocketWorldPos
        ? _tmpVecB.copy(this.berryWorldPos).add(avgDelta).sub(this.graspStartPocketWorldPos)
        : null);
    const anchorPullDist = anchorPullVec ? anchorPullVec.length() : 0;
    if (palmPullVec) {
      if (anchorPullDist < 0.011) return false;
    } else if (deltaLen < 0.016 && anchorPullDist < 0.016) {
      return false;
    }

    const sweptVel = _tmpSweptVel.copy(avgDelta).divideScalar(safeDt);
    const desiredPull = _tmpDir
      .copy(avgDelta)
      .multiplyScalar(42.0)
      .addScaledVector(handVelocity.lengthSq() > 1e-4 ? handVelocity : sweptVel, 5.5);
    if (anchorPullVec && anchorPullDist > 0.005) {
      desiredPull.addScaledVector(anchorPullVec, 34.0);
    }

    const effectiveNormalN = Math.max(this.prevPinchNormalForceN, currNormalForceN);
    const maxFrictionPullN = BERRY_COULOMB_MU * effectiveNormalN;
    const desiredMag = desiredPull.length();
    const transmittedPullN = Math.min(desiredMag, maxFrictionPullN, 1.45);
    if (transmittedPullN <= 1e-4) return false;

    desiredPull.multiplyScalar(transmittedPullN / desiredMag);
    this.appliedPullForceN = Math.max(this.appliedPullForceN * 0.78, transmittedPullN);
    if (this.onPullApplied) {
      this.onPullApplied(desiredPull);
    }

    const ratio = transmittedPullN / this.detachmentForceN;
    this.pullStrain = Math.min(1.0, Math.max(this.pullStrain, ratio * 0.85));

    if (transmittedPullN < this.detachmentForceN) {
      // Unripe / turning berry resisted pull — cane bends, berry stays attached!
      this.pullOffsetM = Math.max(this.pullOffsetM, Math.min(0.004, ratio * 0.009));
      return false;
    }

    // Ripe berry cleanly detaches and rides strictly between the NEW-frame closed rubber pads!
    this.pullOffsetM = 0.009;
    this.detach(true, desiredPull);
    this.berryWorldPos.add(avgDelta);

    // Collect NEW-frame contacts at advected position so berry seats dead-center between contacting pads
    const newContacts: PadContactSample[] = [];
    let minDot = 1.0;
    let bestA: PadContactSample | null = null;
    let bestB: PadContactSample | null = null;
    for (let i = 0; i < padCapsules.length; i++) {
      const cap = padCapsules[i];
      if (cap.role !== 'finger_pad') continue;
      if (evalSphereVsCapsule(this.berryWorldPos, this.physicalRadius + 0.008, cap, _hitTmp)) {
        const fIdx = cap.fingerIndex !== undefined ? cap.fingerIndex : -1;
        const padVel = padVelocities.get(cap.id) ?? sweptVel;
        const pen = Math.max(0, this.physicalRadius - _hitTmp.signedDist);
        newContacts.push({
          solid: cap,
          fingerIndex: fIdx,
          penetration: pen,
          signedDist: _hitTmp.signedDist,
          normal: _hitTmp.normal.clone(),
          closestOnPad: _hitTmp.closestOnSolid.clone(),
          padVelocity: padVel.clone(),
          normalForceN: effectiveNormalN / prevNearPads,
        });
      }
    }
    for (let i = 0; i < newContacts.length; i++) {
      for (let j = i + 1; j < newContacts.length; j++) {
        if (newContacts[i].fingerIndex >= 0 && newContacts[i].fingerIndex === newContacts[j].fingerIndex) {
          continue;
        }
        const d = newContacts[i].normal.dot(newContacts[j].normal);
        if (d < minDot) {
          minDot = d;
          bestA = newContacts[i];
          bestB = newContacts[j];
        }
      }
    }
    if (bestA && bestB) {
      this.heldPadPairIds = [bestA.solid.id, bestB.solid.id];
    }
    if (newContacts.length > 0) {
      this.projectCenterBetweenPads(newContacts, bestA, bestB, this.elasticStrain);
    }
    this.syncRigidBodyToWorldPos(sweptVel, true);

    this.contactFingerCount = Math.max(2, newContacts.length);
    result.contactFingerCount = this.contactFingerCount;
    result.isPinched = true;
    result.detachedNow = true;
    result.totalNormalForceN = effectiveNormalN;
    return true;
  }

  /**
   * Projects berry world position STRICTLY between contacting finger pads so it NEVER floats
   * outside closed fingers and NEVER sinks through rubber finger pads!
   */
  private projectCenterBetweenPads(
    contacts: PadContactSample[],
    opposingA: PadContactSample | null,
    opposingB: PadContactSample | null,
    strain: number,
  ): void {
    // 1. Anchor toward exact geometric midpoint of opposing contacting pad surfaces
    if (opposingA && opposingB) {
      _tmpVecA.copy(opposingA.closestOnPad).add(opposingB.closestOnPad).multiplyScalar(0.5);
      // Also blend subtly toward all contacting pad surfaces for 3-4 finger tripod/harvest_cup centering
      if (contacts.length > 2) {
        _tmpVecB.set(0, 0, 0);
        for (let i = 0; i < contacts.length; i++) _tmpVecB.add(contacts[i].closestOnPad);
        _tmpVecB.divideScalar(contacts.length);
        _tmpVecA.lerp(_tmpVecB, 0.32);
      }
      this.berryWorldPos.lerp(_tmpVecA, 0.78);
    } else if (contacts.length >= 2) {
      _tmpVecB.set(0, 0, 0);
      for (let i = 0; i < contacts.length; i++) _tmpVecB.add(contacts[i].closestOnPad);
      _tmpVecB.divideScalar(contacts.length);
      this.berryWorldPos.lerp(_tmpVecB, 0.65);
    }

    // 2. Hard non-penetration projection against every contacting pad (allowing only real compressed radius!)
    const compressedRadius = this.physicalRadius * Math.max(0.45, 1.0 - strain * 0.85);
    for (let iter = 0; iter < 2; iter++) {
      for (let i = 0; i < contacts.length; i++) {
        const cap = contacts[i].solid;
        if (evalSphereVsSolid(this.berryWorldPos, compressedRadius, cap, _hitTmp)) {
          this.berryWorldPos.addScaledVector(_hitTmp.normal, _hitTmp.penetration * 0.65);
        }
      }
    }
  }

  private applyViscoelasticStrain(
    targetStrain: number,
    dt: number,
    contactFingers: Set<number>,
    rupturingFingers: [boolean, boolean, boolean, boolean],
    result: SoftBodyPinchResult,
    allowPlasticDamage = true,
  ): void {
    const yieldS = this.visuals.yieldStrain;
    const ruptureS = this.visuals.ruptureStrain;

    // 1. Elastic strain responds smoothly to current compression (recovers fully on release!)
    const elasticTarget = Math.min(targetStrain, yieldS);
    this.elasticStrain = THREE.MathUtils.lerp(
      this.elasticStrain,
      elasticTarget,
      Math.min(1, dt * 20),
    );

    // 2. Permanent plastic deformation & bruising above yieldStrain (~0.14 ripe) — gated on active squeeze!
    if (allowPlasticDamage && targetStrain > yieldS) {
      const excess = targetStrain - yieldS;
      const plasticRate = this.ripeness >= 0.88 ? 1.85 : 1.35;
      const targetPlastic = Math.min(0.42, excess * 1.45);
      if (targetPlastic > this.plasticStrain) {
        this.plasticStrain = Math.min(
          0.42,
          this.plasticStrain + Math.min(targetPlastic - this.plasticStrain, excess * plasticRate * dt + 0.002),
        );
      }
      // Map plasticStrain smoothly to bruiseLevel [0..0.82] so bruised berries stay distinct from ruptured (qualityScore === 0)!
      const bruiseFromPlastic = THREE.MathUtils.clamp(this.plasticStrain / 0.28, 0, 0.82);
      if (bruiseFromPlastic > this.bruiseLevel) {
        this.bruiseLevel = bruiseFromPlastic;
      }
    }

    // 3. Catastrophic squish / rupture above ruptureStrain (~0.34 ripe, ~1.75 N)!
    if (allowPlasticDamage && (targetStrain >= ruptureS || this.plasticStrain >= 0.28)) {
      if (!this.squished) {
        this.squished = true;
        this.plasticStrain = Math.max(this.plasticStrain, 0.36);
        this.bruiseLevel = 1.0;
        result.rupturedNow = true;
        for (const fIdx of contactFingers) {
          if (fIdx >= 0 && fIdx < 4) rupturingFingers[fIdx] = true;
        }
        if (this.onRuptured) {
          this.onRuptured(this, this.berryWorldPos.clone(), this.squeezeAxisWorld.clone());
        }
      } else {
        for (const fIdx of contactFingers) {
          if (fIdx >= 0 && fIdx < 4) rupturingFingers[fIdx] = true;
        }
      }
    }

    this.refreshMaterialAndSquish();
  }

  private relaxElasticStrain(dt: number): void {
    const decay = Math.exp(-16.0 * dt);
    for (let k = 0; k < 4; k++) {
      if (this.shaderUniforms.uIndentDepths.value[k] > 1e-5) {
        this.shaderUniforms.uIndentDepths.value[k] *= decay;
        if (this.shaderUniforms.uIndentDepths.value[k] < 0.00005) {
          this.shaderUniforms.uIndentDepths.value[k] = 0;
        }
      }
    }
    if (this.elasticStrain > 1e-4) {
      this.elasticStrain = Math.max(0, this.elasticStrain * Math.exp(-14.0 * dt));
      if (this.elasticStrain < 0.001) this.elasticStrain = 0;
      this.refreshMaterialAndSquish();
    }
  }

  private syncRigidBodyToWorldPos(vel: THREE.Vector3, zeroGravity: boolean): void {
    if (this.rigidBody) {
      if (this.state === 'held' || zeroGravity) {
        // Analytic soft-body solver owns held berry pose — keep Rapier body kinematic & collider disabled
        // so kinematic finger capsules NEVER railgun-eject the 4.5g berry!
        this.rigidBody.setTranslation(
          { x: this.berryWorldPos.x, y: this.berryWorldPos.y, z: this.berryWorldPos.z },
          false,
        );
        this.rigidBody.setNextKinematicTranslation({
          x: this.berryWorldPos.x,
          y: this.berryWorldPos.y,
          z: this.berryWorldPos.z,
        });
      } else {
        this.rigidBody.setGravityScale(1.0, true);
        this.rigidBody.setTranslation(
          { x: this.berryWorldPos.x, y: this.berryWorldPos.y, z: this.berryWorldPos.z },
          true,
        );
        this.rigidBody.setLinvel(
          {
            x: THREE.MathUtils.clamp(vel.x, -1.2, 1.2),
            y: THREE.MathUtils.clamp(vel.y, -1.2, 1.2),
            z: THREE.MathUtils.clamp(vel.z, -1.2, 1.2),
          },
          true,
        );
      }
    }
    _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
    this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
    this.fruitGroup.quaternion.copy(this.berryWorldQuat);
  }

  public applyCarrierDelta(
    deltaPos: THREE.Vector3,
    deltaQuat: THREE.Quaternion,
    pivotWorldPos: THREE.Vector3,
  ): void {
    if (this.state !== 'binned') return;
    const hasMove = deltaPos.lengthSq() > 1e-10;
    const hasRot = Math.abs(deltaQuat.w) < 0.9999999;
    if (!hasMove && !hasRot) return;

    if (this.rigidBody) {
      const t = this.rigidBody.translation();
      const r = this.rigidBody.rotation();
      _tmpVecA.set(t.x, t.y, t.z).sub(pivotWorldPos);
      if (hasRot) _tmpVecA.applyQuaternion(deltaQuat);
      _tmpVecA.add(pivotWorldPos).add(deltaPos);

      _tmpQuat.set(r.x, r.y, r.z, r.w);
      if (hasRot) _tmpQuat.premultiply(deltaQuat).normalize();

      this.rigidBody.setTranslation({ x: _tmpVecA.x, y: _tmpVecA.y, z: _tmpVecA.z }, true);
      this.rigidBody.setRotation(
        { x: _tmpQuat.x, y: _tmpQuat.y, z: _tmpQuat.z, w: _tmpQuat.w },
        true,
      );
      if (hasRot) {
        const lv = this.rigidBody.linvel();
        _tmpVecB.set(lv.x, lv.y, lv.z).applyQuaternion(deltaQuat);
        this.rigidBody.setLinvel({ x: _tmpVecB.x, y: _tmpVecB.y, z: _tmpVecB.z }, true);
        const av = this.rigidBody.angvel();
        _tmpVecB.set(av.x, av.y, av.z).applyQuaternion(deltaQuat);
        this.rigidBody.setAngvel({ x: _tmpVecB.x, y: _tmpVecB.y, z: _tmpVecB.z }, true);
      }

      this.berryWorldPos.copy(_tmpVecA);
      this.berryWorldQuat.copy(_tmpQuat);
    } else {
      this.berryWorldPos.sub(pivotWorldPos).applyQuaternion(deltaQuat).add(pivotWorldPos).add(deltaPos);
      this.berryWorldQuat.premultiply(deltaQuat).normalize();
    }

    _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
    this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
    this.fruitGroup.quaternion.copy(this.berryWorldQuat);
  }

  public syncAttachedPose(worldPos: THREE.Vector3, worldQuat: THREE.Quaternion, dt: number): void {
    this.pedicelAnchorWorldPos.copy(worldPos);
    this.baseStemDroopQuat.copy(worldQuat);

    if (dt > 0) {
      const safeDt = Math.min(0.05, Math.max(1 / 240, dt));
      // Step 2-DOF critically damped botanical pedicel smoothly back to rest!
      // kPed = 14.5 (omega_n = 3.81 rad/s), cPed = 6.4 -> zeta = 0.84 (silky weighted return, zero jiggling/whipping!)
      const kPed = 14.5;
      const cPed = 6.4;
      const damp = Math.exp(-cPed * safeDt);
      this.pedicelVelX = (this.pedicelVelX - this.pedicelSwingX * kPed * safeDt) * damp;
      this.pedicelVelZ = (this.pedicelVelZ - this.pedicelSwingZ * kPed * safeDt) * damp;
      const pedVelMag = Math.hypot(this.pedicelVelX, this.pedicelVelZ);
      if (pedVelMag > 2.4) {
        const s = 2.4 / pedVelMag;
        this.pedicelVelX *= s;
        this.pedicelVelZ *= s;
      }
      this.pedicelSwingX += this.pedicelVelX * safeDt;
      this.pedicelSwingZ += this.pedicelVelZ * safeDt;
      const angMag = Math.hypot(this.pedicelSwingX, this.pedicelSwingZ);
      if (angMag > 0.96) {
        const s = 0.96 / angMag;
        this.pedicelSwingX *= s;
        this.pedicelSwingZ *= s;
      } else if (angMag < 1e-4 && Math.hypot(this.pedicelVelX, this.pedicelVelZ) < 1e-3) {
        this.pedicelSwingX = 0;
        this.pedicelSwingZ = 0;
        this.pedicelVelX = 0;
        this.pedicelVelZ = 0;
      }

      if (this.state === 'attached') {
        this.pullStrain = Math.max(0, this.pullStrain - safeDt * 4.5);
        this.appliedPullForceN = Math.max(0, this.appliedPullForceN - safeDt * 6.0);
        this.strainOffsetLocal.multiplyScalar(Math.max(0, 1 - safeDt * 10));
        if (!this.wasPinchedPrevFrame && this.pullOffsetM > 1e-5) {
          this.pullOffsetM = Math.max(0, this.pullOffsetM - safeDt * 0.032);
        }
        if (this.contactFingerCount === 0) {
          this.relaxElasticStrain(safeDt);
        }
      }
    }

    this.updateAttachedTransformsFromSwing();
  }

  /**
   * Direct programmatic force API (supports manual testing of pull/bruise/rupture forces).
   */
  public applyGripForce(forceVecWorld: THREE.Vector3, squeezeForceN: number, dt = 1 / 60): boolean {
    const safeDt = Math.max(1 / 240, Math.min(0.05, dt));

    // Convert squeezeForceN cleanly into viscoelastic strain for direct API consistency
    if (squeezeForceN > 0.05) {
      const K_scale = this.visuals.stiffnessK * 0.050;
      const equivStrain = THREE.MathUtils.clamp(Math.pow(squeezeForceN / K_scale, 1 / 1.25), 0, 0.56);
      const dummyResult: SoftBodyPinchResult = {
        contactFingerCount: 2,
        isPinched: true,
        detachedNow: false,
        rupturedNow: false,
        totalNormalForceN: squeezeForceN,
        pinchAxisWorld: this.squeezeAxisWorld.clone(),
        perFingerForcesN: [0, 0, 0, 0],
        perFingerDepthM: [0, 0, 0, 0],
        rupturingFingers: [false, false, false, false],
        debugContacts: [],
      };
      this.applyViscoelasticStrain(equivStrain, safeDt, new Set([0, 3]), dummyResult.rupturingFingers, dummyResult);
    }

    if (this.state !== 'attached') return false;

    const pullMag = forceVecWorld.length();
    this.appliedPullForceN = Math.max(this.appliedPullForceN * 0.82, pullMag);

    if (pullMag > 1e-4 && this.onPullApplied) {
      this.onPullApplied(forceVecWorld);
    }

    const ratio = pullMag / this.detachmentForceN;
    this.pullStrain = Math.min(1.0, Math.max(this.pullStrain, ratio * 0.85));

    _tmpDir.copy(forceVecWorld).applyQuaternion(_tmpQuat.copy(this.stemWorldQuat).invert());
    this.strainOffsetLocal.set(
      THREE.MathUtils.clamp(_tmpDir.x * 0.0012, -0.0025, 0.0025),
      THREE.MathUtils.clamp(_tmpDir.y * 0.0012, -0.004, 0.001),
      THREE.MathUtils.clamp(_tmpDir.z * 0.0012, -0.0025, 0.0025),
    );

    if (pullMag >= this.detachmentForceN) {
      this.detach(true, forceVecWorld);
      return true;
    }

    return false;
  }

  public detach(startHeld: boolean, pullHint?: THREE.Vector3): void {
    if (this.state !== 'attached') return;

    this.stemAttachmentGroup.updateMatrixWorld(true);
    this.fruitGroup.getWorldPosition(_tmpVecA);
    this.fruitGroup.getWorldQuaternion(_tmpQuat);

    this.fruitGroup.removeFromParent();
    this.detachedParentGroup.add(this.fruitGroup);

    _tmpVecB.set(0, -0.0022, 0).applyQuaternion(_tmpQuat);
    _tmpVecA.add(_tmpVecB);

    this.fruitGroup.position.copy(_tmpVecA);
    this.fruitGroup.quaternion.copy(_tmpQuat);

    const comOffset = _tmpVecB.set(0, -0.0092 * this.baseScale, 0).applyQuaternion(_tmpQuat);
    this.berryWorldPos.copy(_tmpVecA).add(comOffset);
    this.berryWorldQuat.copy(_tmpQuat);
    this.prevBerryWorldPos.copy(this.berryWorldPos);

    this.state = startHeld ? 'held' : 'falling';
    this.detachedAgeSec = 0;
    this.fallRestSec = 0;
    this.heldLossGraceFrames = 0;
    this.wasPinchedPrevFrame = false;
    this.prevPinchNormalForceN = 0;
    this.graspStartPocketWorldPos = null;
    this.graspStartPalmWorldPos = null;
    this.attachedGraspGraceFrames = 0;
    this.pullOffsetM = 0;

    this.createRapierDynamicBody(pullHint);

    if (this.onDetached) {
      this.onDetached(this);
    }
  }

  private createRapierDynamicBody(pullHint?: THREE.Vector3): void {
    if (!this.physicsWorld.ready || this.rigidBody) return;
    const RAPIER = this.physicsWorld.rapier;
    const world = this.physicsWorld.world;

    // While held between rubber pads, keep Rapier body kinematic & collider disabled so Rapier3D
    // never railgun-ejects the 4.5g berry out of infinite-mass kinematic finger capsules!
    const isHeld = this.state === 'held';
    const bodyDesc = (isHeld
      ? RAPIER.RigidBodyDesc.kinematicPositionBased()
      : RAPIER.RigidBodyDesc.dynamic()
    )
      .setTranslation(this.berryWorldPos.x, this.berryWorldPos.y, this.berryWorldPos.z)
      .setRotation({
        x: this.berryWorldQuat.x,
        y: this.berryWorldQuat.y,
        z: this.berryWorldQuat.z,
        w: this.berryWorldQuat.w,
      })
      .setLinearDamping(BERRY_AIR_LINEAR_DAMPING)
      .setAngularDamping(3.8)
      .setCcdEnabled(true)
      .setCanSleep(false);

    const body = world.createRigidBody(bodyDesc);
    if (isHeld) {
      body.setGravityScale(0.0, false);
    }

    // Analytic solveSoftBodyContacts() owns 100% of berry-vs-hand contact: exclude HAND_FINGERS & ROBOT_ARM
    // from Rapier rigid-body mask so releasing a 4.5g berry near opening fingers NEVER railgun-launches it!
    const berryRapierGroups = makeCollisionGroups(
      CollisionGroups.BERRIES,
      CollisionGroups.TERRAIN |
        CollisionGroups.ROBOT_BASE |
        CollisionGroups.HARVEST_BIN |
        CollisionGroups.BERRIES,
    );

    const colliderDesc = RAPIER.ColliderDesc.ball(this.physicalRadius)
      .setMass(BERRY_MASS_KG)
      .setFriction(0.92)
      .setRestitution(0.06)
      .setCollisionGroups(berryRapierGroups)
      .setActiveEvents(RAPIER.ActiveEvents.COLLISION_EVENTS);

    const collider = world.createCollider(colliderDesc, body);
    if (isHeld) {
      collider.setEnabled(false);
    }
    this.physicsWorld.registerColliderTag(collider.handle, {
      kind: 'berry',
      id: this.id,
      subId: this.bushId,
    });

    if (pullHint && this.state === 'falling') {
      const clamped = _tmpVecA.copy(pullHint).clampLength(0, 0.25);
      body.setLinvel({ x: clamped.x, y: clamped.y - 0.05, z: clamped.z }, true);
    }

    this.rigidBody = body;
    this.collider = collider;
    this.hasBinRapierMargin = false;
  }

  private setBinRapierMargin(active: boolean): void {
    if (this.hasBinRapierMargin === active) return;
    this.hasBinRapierMargin = active;
    if (this.collider) {
      this.collider.setRadius(active ? this.physicalRadius + BINNED_RAPIER_MARGIN_M : this.physicalRadius);
    }
  }

  public releaseFromHand(handVelocity?: THREE.Vector3): void {
    if (this.state !== 'held') return;
    this.state = 'falling';
    this.setBinRapierMargin(false);
    this.fallRestSec = 0;
    this.heldLossGraceFrames = 0;
    this.graspStartPocketWorldPos = null;
    this.graspStartPalmWorldPos = null;
    this.attachedGraspGraceFrames = 0;

    if (this.rigidBody && this.physicsWorld.ready) {
      const RAPIER = this.physicsWorld.rapier;
      // Restore full Rapier3D dynamic gravity + HarvestBin/terrain collision the exact instant fingers release!
      this.rigidBody.setBodyType(RAPIER.RigidBodyType.Dynamic, true);
      this.rigidBody.setTranslation(
        { x: this.berryWorldPos.x, y: this.berryWorldPos.y, z: this.berryWorldPos.z },
        true,
      );
      this.rigidBody.setRotation(
        {
          x: this.berryWorldQuat.x,
          y: this.berryWorldQuat.y,
          z: this.berryWorldQuat.z,
          w: this.berryWorldQuat.w,
        },
        true,
      );
      this.rigidBody.setGravityScale(1.0, true);
      if (this.collider) {
        this.collider.setEnabled(true);
      }
      const vx = handVelocity ? THREE.MathUtils.clamp(handVelocity.x * 0.35, -0.35, 0.35) : 0;
      const vy = handVelocity ? THREE.MathUtils.clamp(handVelocity.y * 0.35, -0.35, 0.08) : -0.04;
      const vz = handVelocity ? THREE.MathUtils.clamp(handVelocity.z * 0.35, -0.35, 0.35) : 0;
      this.rigidBody.setLinvel({ x: vx, y: vy, z: vz }, true);
      this.rigidBody.setAngvel({ x: 0, y: 0, z: 0 }, true);
      this.rigidBody.wakeUp();
    }
  }

  public markHeld(): void {
    if (this.state === 'falling' || this.state === 'dropped') {
      this.state = 'held';
      this.setBinRapierMargin(false);
      this.heldLossGraceFrames = 0;
      if (this.rigidBody && this.physicsWorld.ready) {
        const RAPIER = this.physicsWorld.rapier;
        this.rigidBody.setBodyType(RAPIER.RigidBodyType.KinematicPositionBased, false);
        this.rigidBody.setGravityScale(0.0, false);
      }
      if (this.collider) {
        this.collider.setEnabled(false);
      }
    }
  }

  public syncDetachedPhysics(dt: number): void {
    if (this.state === 'attached') return;
    this.detachedAgeSec += dt;

    if (this.state === 'held') {
      // Analytic soft-body solver strictly owns held berry position between rubber pads — never overwrite from Rapier!
      _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
      this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
      this.fruitGroup.quaternion.copy(this.berryWorldQuat);
      return;
    }

    this.relaxElasticStrain(dt);

    if (this.rigidBody) {
      const t = this.rigidBody.translation();
      const r = this.rigidBody.rotation();
      this.berryWorldPos.set(t.x, t.y, t.z);
      this.berryWorldQuat.set(r.x, r.y, r.z, r.w);

      if (t.y < 0.008) {
        this.berryWorldPos.y = 0.008;
        this.rigidBody.setTranslation({ x: t.x, y: 0.008, z: t.z }, true);
        const lv = this.rigidBody.linvel();
        if (lv.y < 0) {
          this.rigidBody.setLinvel({ x: lv.x * 0.5, y: 0, z: lv.z * 0.5 }, true);
        }
      }

      _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
      this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
      this.fruitGroup.quaternion.copy(this.berryWorldQuat);
    } else {
      if (this.state === 'falling') {
        this.berryWorldPos.y = Math.max(0.01, this.berryWorldPos.y - 1.5 * dt);
      }
      _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
      this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
      this.fruitGroup.quaternion.copy(this.berryWorldQuat);
    }
  }

  /** True when this berry has an active dynamic Rapier body (falling, dropped, or binned). */
  public isLooseDynamicBody(): boolean {
    if (this.state !== 'falling' && this.state !== 'dropped' && this.state !== 'binned') return false;
    return !!this.rigidBody && this.rigidBody.isDynamic();
  }

  /** Contact radius of the (possibly squeezed) berry body for bin containment & pair separation. */
  public keepOutRadiusM(): number {
    return this.physicalRadius * Math.max(0.45, 1 - this.elasticStrain * 0.85);
  }

  /** Reads this loose berry's current Rapier body position and linear velocity (false if absent). */
  public readLooseBodyState(posOut: THREE.Vector3, velOut: THREE.Vector3): boolean {
    if (!this.rigidBody) return false;
    const t = this.rigidBody.translation();
    posOut.set(t.x, t.y, t.z);
    const lv = this.rigidBody.linvel();
    velOut.set(lv.x, lv.y, lv.z);
    return true;
  }

  /** Writes constrained world position and linear velocity back to this loose berry's Rapier body. */
  public writeLooseBodyState(pos: THREE.Vector3, vel: THREE.Vector3): void {
    if (!this.rigidBody) return;
    this.rigidBody.setTranslation({ x: pos.x, y: pos.y, z: pos.z }, true);
    this.rigidBody.setLinvel({ x: vel.x, y: vel.y, z: vel.z }, true);
  }

  public syncBinStatus(isInsideBin: (pos: THREE.Vector3) => boolean, dt: number): void {
    if (this.state === 'attached' || this.state === 'held') return;

    if (this.rigidBody) {
      const t = this.rigidBody.translation();
      const r = this.rigidBody.rotation();
      this.berryWorldPos.set(t.x, t.y, t.z);
      this.berryWorldQuat.set(r.x, r.y, r.z, r.w);
      _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
      this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
      this.fruitGroup.quaternion.copy(this.berryWorldQuat);
    }

    if (isInsideBin(this.berryWorldPos)) {
      this.state = 'binned';
      this.setBinRapierMargin(true);
      this.binStableSec += dt;
      if (this.rigidBody && this.binStableSec > 0.12) {
        this.rigidBody.setLinearDamping(4.6);
        this.rigidBody.setAngularDamping(6.2);
      }
    } else if (this.state === 'binned') {
      this.setBinRapierMargin(false);
      this.binStableSec = 0;
      if (this.rigidBody) {
        // Left the bin (tipped out / carried out): back to free flight / rolling, not the in-bin settle damping
        this.rigidBody.setLinearDamping(BERRY_AIR_LINEAR_DAMPING);
        this.rigidBody.setAngularDamping(3.8);
      }
      if (this.berryWorldPos.y < 0.16) {
        this.state = 'dropped';
      } else {
        this.state = 'falling';
        this.fallRestSec = 0;
      }
    } else if (this.state === 'falling') {
      if (this.berryWorldPos.y < 0.12 && this.detachedAgeSec > 0.35) {
        this.state = 'dropped';
        if (this.bruiseLevel < 0.22) {
          this.bruiseLevel = Math.min(1, this.bruiseLevel + 0.18);
          this.plasticStrain = Math.max(this.plasticStrain, 0.05);
          this.refreshMaterialAndSquish();
        }
      } else if (this.rigidBody && this.detachedAgeSec > 0.8) {
        // Came to rest above the ground outside the bin (trellis crossbar / wire, platform chassis): it is lost
        // to the harvest just like a berry on the ground, so it must not stay 'falling' forever
        const v = this.rigidBody.linvel();
        if (v.x * v.x + v.y * v.y + v.z * v.z < FALL_REST_SPEED_MPS * FALL_REST_SPEED_MPS) {
          this.fallRestSec += dt;
          if (this.fallRestSec >= FALL_REST_CONFIRM_SEC) this.state = 'dropped';
        } else {
          this.fallRestSec = 0;
        }
      }
    }
  }

  /**
   * Updates material coloration (bruised dark wine / ruptured wet crushed crimson) AND applies
   * real 3D directional volume-preserving squish tensor R * diag(s_perp, s_axial, s_perp) * R^T
   * along the actual finger pinch axis!
   */
  private refreshMaterialAndSquish(): void {
    const b = this.bruiseLevel;
    this.shaderUniforms.uBruise.value = b;

    if (this.squished) {
      this.berryMaterial.color.copy(this.visuals.baseColor).lerp(COLOR_SQUISHED, 0.86);
      // Ruptured mashed raspberry looks wet & juicy-glossy dark crimson!
      this.berryMaterial.roughness = 0.22;
      this.berryMaterial.clearcoat = 0.42;
      this.berryMaterial.clearcoatRoughness = 0.16;
    } else {
      this.berryMaterial.color.copy(this.visuals.baseColor).lerp(COLOR_BRUISED, b * 0.78);
      const wetRoughScale = 1.0 - this.wetness * 0.32;
      this.berryMaterial.roughness = THREE.MathUtils.clamp(
        (this.visuals.roughness - b * 0.10) * wetRoughScale,
        0.28,
        0.92,
      );
      // Never exactly 0: three.js compiles a separate shader variant for clearcoat > 0, so the first ruptured
      // (clearcoat 0.42) berry stalled the frame for a program compile (41 fps dip at the hard_crush burst, V8)
      this.berryMaterial.clearcoat = THREE.MathUtils.clamp(
        this.wetness * 0.12 + b * 0.14,
        0.001,
        0.26,
      );
      this.berryMaterial.clearcoatRoughness = THREE.MathUtils.clamp(
        0.42 - this.wetness * 0.12 - b * 0.10,
        0.20,
        0.65,
      );
    }

    // Directional volume-preserving 3D squish along actual finger pinch axis!
    // Pair gentle global directional ovaling with true per-contact GPU local fingertip indentation;
    // on catastrophic rupture (squished), flatten dramatically!
    const totalStrain = THREE.MathUtils.clamp(
      this.elasticStrain * 0.55 + this.plasticStrain * 0.78 + (this.squished ? 0.24 : 0),
      0,
      0.56,
    );
    this.hairMesh.visible = !this.squished && this.elasticStrain < 0.08 && this.plasticStrain < 0.06;

    if (totalStrain > 0.002) {
      // Transform world squeeze axis into fruitGroup's local space
      _tmpQuatInv.copy(this.berryWorldQuat).invert();
      _tmpDir.copy(this.squeezeAxisWorld).applyQuaternion(_tmpQuatInv).normalize();
      if (_tmpDir.lengthSq() < 1e-4) _tmpDir.set(1, 0, 0);

      // Align deformPivot's local Y axis with the local squeeze axis
      _tmpQuat.setFromUnitVectors(_upY, _tmpDir);
      this.deformPivot.quaternion.copy(_tmpQuat);

      const sAxial = Math.max(0.42, 1.0 - totalStrain);
      const sPerp = 1.0 / Math.sqrt(Math.max(0.38, 1.0 - 0.85 * totalStrain));
      this.deformPivot.scale.set(sPerp, sAxial, sPerp);

      // Counter-rotate child mesh so drupelets compress along squeezeAxis WITHOUT spinning!
      this.deformCounterRot.quaternion.copy(_tmpQuat).invert();
    } else {
      this.deformPivot.quaternion.identity();
      this.deformPivot.scale.set(1, 1, 1);
      this.deformCounterRot.quaternion.identity();
    }
  }

  public toBerryInfo(): BerryInfo {
    return {
      id: this.id,
      ripeness: Number(this.ripeness.toFixed(3)),
      state: this.state,
      bruiseLevel: Number(this.bruiseLevel.toFixed(3)),
      qualityScore: this.getQualityScore(),
      worldPos: [this.berryWorldPos.x, this.berryWorldPos.y, this.berryWorldPos.z] as Vec3Tuple,
      receptacleWorldPos: [
        this.receptacleWorldPos.x,
        this.receptacleWorldPos.y,
        this.receptacleWorldPos.z,
      ] as Vec3Tuple,
      detachmentForceN: Number(this.detachmentForceN.toFixed(3)),
      appliedPullForceN: Number(this.appliedPullForceN.toFixed(3)),
      caneId: this.caneId,
      bushId: this.bushId,
      elasticStrain: Number(this.elasticStrain.toFixed(4)),
      plasticStrain: Number(this.plasticStrain.toFixed(4)),
      squished: this.squished,
      contactFingerCount: this.contactFingerCount,
      pedicelDeflectionRad: Number(this.getPedicelDeflectionRad().toFixed(4)),
      pullOffsetM: Number(this.pullOffsetM.toFixed(4)),
      radiusM: Number(this.physicalRadius.toFixed(5)),
    };
  }

  public exportReplayState(): TraceBerrySnapshot {
    const snap: TraceBerrySnapshot = {
      id: this.id,
      state: this.state,
      pos: [
        Math.round(this.berryWorldPos.x * 10000) / 10000,
        Math.round(this.berryWorldPos.y * 10000) / 10000,
        Math.round(this.berryWorldPos.z * 10000) / 10000,
      ],
      quat: [
        Math.round(this.berryWorldQuat.x * 10000) / 10000,
        Math.round(this.berryWorldQuat.y * 10000) / 10000,
        Math.round(this.berryWorldQuat.z * 10000) / 10000,
        Math.round(this.berryWorldQuat.w * 10000) / 10000,
      ] as QuatTuple,
      bruise: Math.round(this.bruiseLevel * 1000) / 1000,
    };

    const hasDeform = this.elasticStrain > 0.001 || this.plasticStrain > 0.001 || this.squished;
    if (this.elasticStrain > 0.001) {
      snap.elasticStrain = Math.round(this.elasticStrain * 1000) / 1000;
    }
    if (this.plasticStrain > 0.001) {
      snap.plasticStrain = Math.round(this.plasticStrain * 1000) / 1000;
    }
    if (this.squished) {
      snap.squished = true;
    }
    if (hasDeform) {
      snap.squeezeAxis = [
        Math.round(this.squeezeAxisWorld.x * 1000) / 1000,
        Math.round(this.squeezeAxisWorld.y * 1000) / 1000,
        Math.round(this.squeezeAxisWorld.z * 1000) / 1000,
      ];
    }
    if (this.state === 'attached') {
      if (Math.abs(this.pedicelSwingX) + Math.abs(this.pedicelSwingZ) > 2e-4) {
        snap.stemSwing = [Math.round(this.pedicelSwingX * 10000) / 10000, Math.round(this.pedicelSwingZ * 10000) / 10000];
      }
      if (this.pullOffsetM > 2e-5) snap.stemSlip = Math.round(this.pullOffsetM * 100000) / 100000;
    }
    return snap;
  }

  /**
   * Replay of an attached berry: bends the pedicel (2 swing angles) and slips the berry along its receptacle so its
   * centre lands on the recorded position (live pushes / pulls are replayed instead of the rest pose, which put
   * fingers 5-11 mm inside replayed berries). The stem anchor comes from the replayed spur pose. Replay only: the live
   * simulation never calls it.
   */
  private solveReplayAttachedPose(target: Vec3Tuple, toleranceM = 0.0003): void {
    this.updateAttachedTransformsFromSwing();
    _tmpResP0.set(target[0], target[1], target[2]);
    let err2 = this.berryWorldPos.distanceToSquared(_tmpResP0);
    if (err2 < toleranceM * toleranceM) return;
    const h = 0.01;
    const hs = 0.001;
    for (let it = 0; it < 6; it++) {
      _tmpResEscape.copy(_tmpResP0).sub(this.berryWorldPos);
      const sx = this.pedicelSwingX;
      const sz = this.pedicelSwingZ;
      const sl = this.pullOffsetM;
      _tmpVecD.copy(this.berryWorldPos);
      this.pedicelSwingX = sx + h;
      this.updateAttachedTransformsFromSwing();
      _tmpResJx.copy(this.berryWorldPos).sub(_tmpVecD).divideScalar(h);
      this.pedicelSwingX = sx;
      this.pedicelSwingZ = sz + h;
      this.updateAttachedTransformsFromSwing();
      _tmpResJz.copy(this.berryWorldPos).sub(_tmpVecD).divideScalar(h);
      this.pedicelSwingZ = sz;
      this.pullOffsetM = sl + hs;
      this.updateAttachedTransformsFromSwing();
      _tmpVecC.copy(this.berryWorldPos).sub(_tmpVecD).divideScalar(hs);
      this.pullOffsetM = sl;
      // Levenberg-Marquardt normal equations of [Jx Jz Js] d = r (damped diagonal, bounded steps)
      const a11 = _tmpResJx.dot(_tmpResJx) * 1.15 + 1e-9;
      const a12 = _tmpResJx.dot(_tmpResJz);
      const a13 = _tmpResJx.dot(_tmpVecC);
      const a22 = _tmpResJz.dot(_tmpResJz) * 1.15 + 1e-9;
      const a23 = _tmpResJz.dot(_tmpVecC);
      const a33 = _tmpVecC.dot(_tmpVecC) * 1.15 + 1e-9;
      const b1 = _tmpResJx.dot(_tmpResEscape);
      const b2 = _tmpResJz.dot(_tmpResEscape);
      const b3 = _tmpVecC.dot(_tmpResEscape);
      const c11 = a22 * a33 - a23 * a23;
      const c12 = a13 * a23 - a12 * a33;
      const c13 = a12 * a23 - a13 * a22;
      const det = a11 * c11 + a12 * c12 + a13 * c13;
      if (Math.abs(det) < 1e-18) break;
      const c22 = a11 * a33 - a13 * a13;
      const c23 = a12 * a13 - a11 * a23;
      const c33 = a11 * a22 - a12 * a12;
      const dX = THREE.MathUtils.clamp((c11 * b1 + c12 * b2 + c13 * b3) / det, -0.25, 0.25);
      const dZ = THREE.MathUtils.clamp((c12 * b1 + c22 * b2 + c23 * b3) / det, -0.25, 0.25);
      const dS = THREE.MathUtils.clamp((c13 * b1 + c23 * b2 + c33 * b3) / det, -0.003, 0.003);
      this.pedicelSwingX = sx + dX;
      this.pedicelSwingZ = sz + dZ;
      const ang = Math.hypot(this.pedicelSwingX, this.pedicelSwingZ);
      if (ang > PEDICEL_CONTACT_MAX_SWING_RAD) {
        this.pedicelSwingX *= PEDICEL_CONTACT_MAX_SWING_RAD / ang;
        this.pedicelSwingZ *= PEDICEL_CONTACT_MAX_SWING_RAD / ang;
      }
      this.pullOffsetM = THREE.MathUtils.clamp(sl + dS, 0, 0.009);
      this.updateAttachedTransformsFromSwing();
      const e2 = this.berryWorldPos.distanceToSquared(_tmpResP0);
      if (e2 >= err2) {
        // No improvement: keep the previous pose
        this.pedicelSwingX = sx;
        this.pedicelSwingZ = sz;
        this.pullOffsetM = sl;
        this.updateAttachedTransformsFromSwing();
        break;
      }
      err2 = e2;
      if (err2 < 1e-8) break;
    }
  }

  public applyReplayState(snap: TraceBerrySnapshot): void {
    const prevBruise = this.bruiseLevel;
    const prevElastic = this.elasticStrain;
    const prevPlastic = this.plasticStrain;
    const prevSquished = this.squished;
    const prevAxisX = this.squeezeAxisWorld.x;
    const prevAxisY = this.squeezeAxisWorld.y;
    const prevAxisZ = this.squeezeAxisWorld.z;

    this.bruiseLevel = THREE.MathUtils.clamp(snap.bruise, 0, 1);
    this.elasticStrain =
      typeof snap.elasticStrain === 'number' ? THREE.MathUtils.clamp(snap.elasticStrain, 0, 0.56) : 0;
    this.plasticStrain =
      typeof snap.plasticStrain === 'number'
        ? THREE.MathUtils.clamp(snap.plasticStrain, 0, 0.56)
        : this.bruiseLevel * 0.16;
    this.squished = typeof snap.squished === 'boolean' ? snap.squished : this.bruiseLevel >= 0.99;
    if (snap.squeezeAxis) {
      this.squeezeAxisWorld.set(snap.squeezeAxis[0], snap.squeezeAxis[1], snap.squeezeAxis[2]);
      if (this.squeezeAxisWorld.lengthSq() > 1e-6) {
        this.squeezeAxisWorld.normalize();
      } else {
        this.squeezeAxisWorld.set(1, 0, 0);
      }
    }
    this.contactFingerCount = snap.state === 'held' ? 3 : 0;
    this.wasPinchedPrevFrame = false;
    this.prevPinchNormalForceN = 0;

    if (snap.state === 'attached') {
      this.setBinRapierMargin(false);
      if (this.fruitGroup.parent !== this.receptacleMountGroup) {
        this.fruitGroup.removeFromParent();
        this.receptacleMountGroup.add(this.fruitGroup);
      }
      this.state = 'attached';
      this.pullStrain = 0;
      this.pullOffsetM = 0;
      this.appliedPullForceN = 0;
      this.strainOffsetLocal.set(0, 0, 0);
      this.pedicelSwingX = 0;
      this.pedicelSwingZ = 0;
      this.pedicelVelX = 0;
      this.pedicelVelZ = 0;
      this.heldPadPairIds = null;
      this.fruitGroup.position.set(0, 0, 0);
      this.fruitGroup.quaternion.identity();

      if (this.rigidBody) {
        this.rigidBody.setGravityScale(0.0, true);
        this.rigidBody.setLinvel({ x: 0, y: 0, z: 0 }, true);
        this.rigidBody.setAngvel({ x: 0, y: 0, z: 0 }, true);
      }

      // Recorded live pose (pushed aside / slipping during a pull), not the rest pose: the recorded stem swing + slip,
      // then a small solve for what the replayed (mm-rounded) spur pose leaves; older traces solve from `pos` alone
      if (snap.stemSwing) {
        this.pedicelSwingX = snap.stemSwing[0];
        this.pedicelSwingZ = snap.stemSwing[1];
      }
      if (typeof snap.stemSlip === 'number') this.pullOffsetM = THREE.MathUtils.clamp(snap.stemSlip, 0, 0.009);
      if (snap.stemAnchorOffset) {
        // Live stem anchor was pushed off the spur attach point by this much (replayed spur pose + offset)
        this.pedicelAnchorWorldPos.x += snap.stemAnchorOffset[0];
        this.pedicelAnchorWorldPos.y += snap.stemAnchorOffset[1];
        this.pedicelAnchorWorldPos.z += snap.stemAnchorOffset[2];
      }
      this.solveReplayAttachedPose(snap.pos, snap.stemSwing || snap.stemSlip !== undefined ? 0.001 : 0.0003);
    } else {
      if (this.fruitGroup.parent !== this.detachedParentGroup) {
        this.fruitGroup.removeFromParent();
        this.detachedParentGroup.add(this.fruitGroup);
      }
      this.state = snap.state;
      this.berryWorldPos.set(snap.pos[0], snap.pos[1], snap.pos[2]);
      this.berryWorldQuat.set(snap.quat[0], snap.quat[1], snap.quat[2], snap.quat[3]).normalize();

      _tmpVecA.set(0, 0.0092 * this.baseScale, 0).applyQuaternion(this.berryWorldQuat);
      this.fruitGroup.position.copy(this.berryWorldPos).add(_tmpVecA);
      this.fruitGroup.quaternion.copy(this.berryWorldQuat);

      if (this.rigidBody) {
        this.rigidBody.setGravityScale(0.0, true);
        this.rigidBody.setTranslation(
          { x: this.berryWorldPos.x, y: this.berryWorldPos.y, z: this.berryWorldPos.z },
          true,
        );
        this.rigidBody.setRotation(
          {
            x: this.berryWorldQuat.x,
            y: this.berryWorldQuat.y,
            z: this.berryWorldQuat.z,
            w: this.berryWorldQuat.w,
          },
          true,
        );
        this.rigidBody.setLinvel({ x: 0, y: 0, z: 0 }, true);
        this.rigidBody.setAngvel({ x: 0, y: 0, z: 0 }, true);
      }
    }

    const axisChanged =
      Math.abs(this.squeezeAxisWorld.x - prevAxisX) > 0.005 ||
      Math.abs(this.squeezeAxisWorld.y - prevAxisY) > 0.005 ||
      Math.abs(this.squeezeAxisWorld.z - prevAxisZ) > 0.005;
    if (
      Math.abs(this.bruiseLevel - prevBruise) > 0.002 ||
      Math.abs(this.elasticStrain - prevElastic) > 0.002 ||
      Math.abs(this.plasticStrain - prevPlastic) > 0.002 ||
      this.squished !== prevSquished ||
      axisChanged
    ) {
      this.refreshMaterialAndSquish();
    }
  }

  public dispose(): void {
    if (this.collider) {
      this.physicsWorld.unregisterColliderTag(this.collider.handle);
      this.collider = null;
    }
    if (this.rigidBody) {
      this.physicsWorld.removeRigidBody(this.rigidBody);
      this.rigidBody = null;
    }
    this.fruitGroup.removeFromParent();
    this.stemAttachmentGroup.removeFromParent();
    this.berryMaterial.dispose();
  }
}
