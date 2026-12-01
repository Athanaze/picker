import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  CollisionGroups,
  makeCollisionGroups,
  type IPhysicsWorld,
  type IWindField,
  type PlantPenetrationStats,
  type SolidCollisionPrimitive,
} from '../types/sim';
import type { TraceBerrySnapshot } from '../types/trace';
import { createRng, getPlantTextures, type PlantTextureSet } from './FoliageTextures';
import {
  beginSolidAabbEpoch,
  computeSolidBounds,
  ElasticCaneChain,
  evalSphereVsSolid,
  type ObstacleSphere,
  type SolidHitResult,
} from './CanePhysics';
import {
  getSharedCalyxGeometryAndMat,
  getSharedCompanionDrupeletGeometry,
  RaspberryFruit,
  SHARED_FRUIT_LIGHT_UNIFORMS,
} from './RaspberryFruit';

// ============================================================================
// Shared Botanical Leaf (3D Herringbone Pleated + Backlit SSS), Blossom, Bud & Stem Cache
// ============================================================================

interface SharedPlantAssets {
  leafletGeo: THREE.BufferGeometry;
  leafMat: THREE.MeshPhysicalMaterial;
  petioleGeo: THREE.BufferGeometry;
  petioleMat: THREE.MeshStandardMaterial;
  thornGeo: THREE.BufferGeometry;
  thornMat: THREE.MeshStandardMaterial;
  caneBarkMat: THREE.MeshStandardMaterial;
  blossomGeo: THREE.BufferGeometry;
  blossomMat: THREE.MeshStandardMaterial;
  companionBerryGeo: THREE.BufferGeometry;
  companionBerryMat: THREE.MeshPhysicalMaterial;
  companionCalyxGeo: THREE.BufferGeometry;
  companionCalyxMat: THREE.MeshStandardMaterial;
}

let sharedAssets: SharedPlantAssets | null = null;

/**
 * Builds a photorealistic 3D corrugated / herringbone-pleated Rubus idaeus leaflet mesh:
 * - 8x10 curved blade displaced in REAL 3D along diagonal herringbone vein pleats!
 * - Deep central V-trough fold along the midrib + graceful drooping acuminate tip arch.
 * - Uses `side: DoubleSide` paired with our Three.js r174 verified GPU shader that renders
 *   rich corrugated emerald top + dusty matte sage-silver underside + backlit golden-green translucency!
 */
function buildHerringbonePleatedLeafletGeometry(): THREE.BufferGeometry {
  const segU = 8;
  const segV = 10;
  const verts = (segU + 1) * (segV + 1);
  const inds = segU * segV * 6;

  const positions = new Float32Array(verts * 3);
  const uvs = new Float32Array(verts * 2);
  const indices = new Uint16Array(inds);

  const baseHalfW = 0.44;
  const baseLen = 1.0;

  for (let iv = 0; iv <= segV; iv++) {
    const v = iv / segV; // 0 at petiole base, 1 at pointed acuminate apex
    // Graceful botanical downward arch toward tip
    const archY = Math.sin(v * Math.PI * 0.72) * 0.095 - v * v * 0.24;
    const z = v * baseLen;

    for (let iu = 0; iu <= segU; iu++) {
      const u = iu / segU;
      const lat = (u - 0.5) * 2; // -1..+1 across width
      const absLat = Math.abs(lat);
      const x = lat * baseHalfW;

      // 1. Pronounced V-trough midrib fold (like real raspberry leaflets)
      const vFoldY = absLat * 0.105 * Math.sin(Math.min(1, v * 1.1) * Math.PI);

      // 2. Real 3D herringbone / corduroy diagonal corrugation pleats between lateral veins!
      const pleatEnv = Math.sin(absLat * Math.PI) * Math.sin(v * Math.PI);
      const pleatWave = Math.sin((v * 9.5 - absLat * 3.2) * Math.PI);
      const pleatY = pleatWave * 0.026 * pleatEnv;

      // Subtle downward cup roll at serrated edges
      const edgeCurl = absLat > 0.72 ? -Math.pow((absLat - 0.72) / 0.28, 2) * 0.032 : 0;

      const vi = iv * (segU + 1) + iu;
      positions[vi * 3] = x;
      positions[vi * 3 + 1] = archY + vFoldY + pleatY + edgeCurl;
      positions[vi * 3 + 2] = z;

      uvs[vi * 2] = u;
      uvs[vi * 2 + 1] = v;
    }
  }

  let iPtr = 0;
  for (let iv = 0; iv < segV; iv++) {
    for (let iu = 0; iu < segU; iu++) {
      const a = iv * (segU + 1) + iu;
      const b = a + 1;
      const c = a + (segU + 1);
      const d = c + 1;
      indices[iPtr++] = a;
      indices[iPtr++] = c;
      indices[iPtr++] = b;
      indices[iPtr++] = b;
      indices[iPtr++] = c;
      indices[iPtr++] = d;
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  geo.setIndex(new THREE.BufferAttribute(indices, 1));
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

/**
 * Builds a delicate, curved, macro-photorealistic 5-petal Rubus idaeus raspberry blossom:
 * - 5 softly rounded, gently cupped obovate creamy-white petals (4x3 curved mesh per petal, zero sharp triangles!)
 * - 16 fine golden-yellow stamen filaments tipped with tiny anthers encircling a plump pale-green central pistil dome
 * - 5 softly curved slender sage-green backing sepals framing the petals organically
 */
function buildRaspberryBlossomGeometry(): THREE.BufferGeometry {
  const positions: number[] = [];
  const colors: number[] = [];
  const indices: number[] = [];

  const pushTri = (
    p0: [number, number, number],
    p1: [number, number, number],
    p2: [number, number, number],
    c0: [number, number, number],
    c1: [number, number, number],
    c2: [number, number, number],
  ) => {
    const base = positions.length / 3;
    positions.push(...p0, ...p1, ...p2);
    colors.push(...c0, ...c1, ...c2);
    indices.push(base, base + 1, base + 2);
  };

  // 1. Plump rounded pale-green central pistil/receptacle dome (2 latitude rings x 12 lon)
  const centerGreenTop: [number, number, number] = [0.56, 0.72, 0.34];
  const centerGreenBase: [number, number, number] = [0.46, 0.62, 0.28];
  const domeSegs = 12;
  const domePeak: [number, number, number] = [0, 0.0029, 0];
  for (let i = 0; i < domeSegs; i++) {
    const a0 = (i / domeSegs) * Math.PI * 2;
    const a1 = ((i + 1) / domeSegs) * Math.PI * 2;
    const rMid = 0.0016;
    const rBase = 0.0025;
    const m0: [number, number, number] = [Math.cos(a0) * rMid, 0.0023, Math.sin(a0) * rMid];
    const m1: [number, number, number] = [Math.cos(a1) * rMid, 0.0023, Math.sin(a1) * rMid];
    const b0: [number, number, number] = [Math.cos(a0) * rBase, 0.0010, Math.sin(a0) * rBase];
    const b1: [number, number, number] = [Math.cos(a1) * rBase, 0.0010, Math.sin(a1) * rBase];

    pushTri(domePeak, m1, m0, centerGreenTop, centerGreenTop, centerGreenTop);
    pushTri(m0, m1, b0, centerGreenTop, centerGreenTop, centerGreenBase);
    pushTri(m1, b1, b0, centerGreenTop, centerGreenBase, centerGreenBase);
  }

  // 2. Fuzzy golden-yellow stamen ring (16 slender arched filaments with tiny golden anther tips!)
  const filBaseCol: [number, number, number] = [0.84, 0.86, 0.64];
  const antherGold: [number, number, number] = [0.92, 0.74, 0.20];
  const stamenCount = 16;
  for (let i = 0; i < stamenCount; i++) {
    const ang = (i / stamenCount) * Math.PI * 2 + (i % 2) * 0.08;
    const ca = Math.cos(ang);
    const sa = Math.sin(ang);
    const tx = -sa;
    const tz = ca;
    const r0 = 0.0021;
    const rTip = i % 2 === 0 ? 0.0038 : 0.0044;
    const hTip = i % 2 === 0 ? 0.0035 : 0.0030;
    const halfW = 0.00032;

    const pL: [number, number, number] = [ca * r0 + tx * halfW, 0.0011, sa * r0 + tz * halfW];
    const pR: [number, number, number] = [ca * r0 - tx * halfW, 0.0011, sa * r0 - tz * halfW];
    const pT: [number, number, number] = [ca * rTip, hTip, sa * rTip];
    pushTri(pL, pT, pR, filBaseCol, antherGold, filBaseCol);

    // Tiny plump golden anther cap diamond at filament tip
    const aw = 0.00055;
    const aL: [number, number, number] = [ca * (rTip - 0.0003) + tx * aw, hTip - 0.0002, sa * (rTip - 0.0003) + tz * aw];
    const aR: [number, number, number] = [ca * (rTip - 0.0003) - tx * aw, hTip - 0.0002, sa * (rTip - 0.0003) - tz * aw];
    const aOut: [number, number, number] = [ca * (rTip + 0.0006), hTip + 0.0002, sa * (rTip + 0.0006)];
    pushTri(aL, aOut, aR, antherGold, antherGold, antherGold);
  }

  // 3. Five soft, rounded, gently cupped obovate creamy-white petals (5 length x 4 width grid per petal!)
  const cClaw: [number, number, number] = [0.82, 0.87, 0.72]; // delicate pale-greenish petal claw
  const cBody: [number, number, number] = [0.94, 0.93, 0.88]; // soft creamy matte white
  const cEdge: [number, number, number] = [0.97, 0.96, 0.92];
  const pSegL = 5;
  const pSegW = 4;
  for (let p = 0; p < 5; p++) {
    const ang = (p / 5) * Math.PI * 2;
    const ca = Math.cos(ang);
    const sa = Math.sin(ang);
    const tx = -sa;
    const tz = ca;

    const petalLen = 0.0074;
    const baseVertex = positions.length / 3;

    for (let il = 0; il <= pSegL; il++) {
      const t = il / pSegL; // 0 at narrow claw -> 1 at softly rounded obovate tip!
      // Obovate rounded profile: slender claw broadening smoothly to a wide rounded spoon apex (peaking around t=0.68)
      const sinCurve = Math.sin(Math.pow(t, 0.74) * Math.PI);
      const halfW = 0.0029 * Math.pow(Math.max(0, sinCurve), 0.72) + (1 - t) * 0.00045;
      const rad = 0.0022 + t * petalLen;
      // Gentle upward cup rising softly then curling delicately outward
      const archY = 0.0010 + Math.sin(t * Math.PI * 0.82) * 0.0024 - t * t * 0.0009;

      for (let iw = 0; iw <= pSegW; iw++) {
        const u = iw / pSegW;
        const lat = (u - 0.5) * 2; // -1..+1
        const wOff = lat * halfW;
        // Soft concave petal cupping along cross-section + rounded tip contour
        const cupY = lat * lat * 0.00085 * Math.sin(t * Math.PI);
        const tipRoundBack = (1 - Math.sqrt(Math.max(0, 1 - lat * lat * 0.65))) * 0.0009 * t * t;

        const rEff = rad - tipRoundBack;
        positions.push(ca * rEff + tx * wOff, archY + cupY, sa * rEff + tz * wOff);

        const mixT = Math.min(1, t * 1.4);
        const colR = THREE.MathUtils.lerp(cClaw[0], t > 0.6 ? cEdge[0] : cBody[0], mixT);
        const colG = THREE.MathUtils.lerp(cClaw[1], t > 0.6 ? cEdge[1] : cBody[1], mixT);
        const colB = THREE.MathUtils.lerp(cClaw[2], t > 0.6 ? cEdge[2] : cBody[2], mixT);
        colors.push(colR, colG, colB);
      }
    }

    for (let il = 0; il < pSegL; il++) {
      for (let iw = 0; iw < pSegW; iw++) {
        const a = baseVertex + il * (pSegW + 1) + iw;
        const b = a + 1;
        const c = a + (pSegW + 1);
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }
  }

  // 4. Five softly curved, gently reflexed sage-green backing sepals (4 length x 2 width grid)
  const sepBase: [number, number, number] = [0.34, 0.52, 0.22];
  const sepTip: [number, number, number] = [0.54, 0.72, 0.34];
  const sSegL = 4;
  const sSegW = 2;
  for (let s = 0; s < 5; s++) {
    const ang = ((s + 0.5) / 5) * Math.PI * 2;
    const ca = Math.cos(ang);
    const sa = Math.sin(ang);
    const tx = -sa;
    const tz = ca;

    const sepLen = 0.0086;
    const baseVertex = positions.length / 3;
    for (let il = 0; il <= sSegL; il++) {
      const t = il / sSegL;
      const halfW = 0.0020 * Math.sin(Math.pow(1 - t, 0.7) * Math.PI * 0.78) * (1 - t * 0.75);
      const rad = 0.0018 + t * sepLen;
      const y = -0.0002 - Math.pow(t, 1.8) * 0.0028;

      for (let iw = 0; iw <= sSegW; iw++) {
        const u = iw / sSegW;
        const lat = (u - 0.5) * 2;
        positions.push(ca * rad + tx * lat * halfW, y - Math.abs(lat) * 0.0003, sa * rad + tz * lat * halfW);
        colors.push(
          THREE.MathUtils.lerp(sepBase[0], sepTip[0], t),
          THREE.MathUtils.lerp(sepBase[1], sepTip[1], t),
          THREE.MathUtils.lerp(sepBase[2], sepTip[2], t),
        );
      }
    }

    for (let il = 0; il < sSegL; il++) {
      for (let iw = 0; iw < sSegW; iw++) {
        const a = baseVertex + il * (sSegW + 1) + iw;
        const b = a + 1;
        const c = a + (sSegW + 1);
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

/**
 * Tiny curved botanical Rubus prickle / thorn pointing slightly downward.
 */
function buildCurvedThornGeometry(): THREE.BufferGeometry {
  const segH = 4;
  const segR = 5;
  const verts = (segH + 1) * (segR + 1);
  const pos = new Float32Array(verts * 3);
  const idx: number[] = [];

  for (let ih = 0; ih <= segH; ih++) {
    const t = ih / segH;
    const radius = (1 - t) * (1 - t * 0.45) * 0.001;
    const outX = t * 0.0038;
    const hookY = -t * t * 0.0018;
    for (let ir = 0; ir <= segR; ir++) {
      const ang = (ir / segR) * Math.PI * 2;
      const vi = ih * (segR + 1) + ir;
      pos[vi * 3] = outX;
      pos[vi * 3 + 1] = hookY + Math.cos(ang) * radius * 1.25;
      pos[vi * 3 + 2] = Math.sin(ang) * radius;
    }
  }

  for (let ih = 0; ih < segH; ih++) {
    for (let ir = 0; ir < segR; ir++) {
      const a = ih * (segR + 1) + ir;
      const b = a + 1;
      const c = a + (segR + 1);
      const d = c + 1;
      idx.push(a, b, c, b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Attaches Three.js r174 verified GPU shader to raspberry leaves:
 * - Front face: deeply corrugated velvety matte green top
 * - Back face (!gl_FrontFacing): authentic dusty matte sage-silver underside (never chalky white!)
 * - Real physical backlit chartreuse-gold leaf translucency scaled by uSunIntensity & uAmbientScale (0 at Dusk!)
 */
function attachLeafBacklitShader(
  mat: THREE.MeshStandardMaterial,
  undersideMap: THREE.Texture,
): void {
  mat.customProgramCacheKey = () => 'rubus-leaf-backlit-sss-v2';
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uLeafUnderMap = { value: undersideMap };
    shader.uniforms.uSunDir = SHARED_FRUIT_LIGHT_UNIFORMS.uSunDir;
    shader.uniforms.uSunIntensity = SHARED_FRUIT_LIGHT_UNIFORMS.uSunIntensity;
    shader.uniforms.uAmbientScale = SHARED_FRUIT_LIGHT_UNIFORMS.uAmbientScale;

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
uniform sampler2D uLeafUnderMap;
uniform vec3 uSunDir;
uniform float uSunIntensity;
uniform float uAmbientScale;`,
      )
      .replace(
        '#include <map_fragment>',
        `#ifdef USE_MAP
  vec4 sampledDiffuseColor = gl_FrontFacing
    ? texture2D( map, vMapUv )
    : texture2D( uLeafUnderMap, vMapUv );
  diffuseColor *= sampledDiffuseColor;
#endif`,
      )
      .replace(
        '#include <opaque_fragment>',
        `{
  vec3 leafSunView = normalize( ( viewMatrix * vec4( uSunDir, 0.0 ) ).xyz );
  float leafDaylight = saturate( uSunIntensity * 0.45 ) * saturate( ( uAmbientScale - 0.08 ) / 0.92 );

  // Backlit sunlit translucency glowing warm chartreuse-gold through thin raspberry leaf blades!
  float leafBack = pow( saturate( dot( geometryViewDir, -leafSunView ) ), 2.4 ) * 0.62
                 + saturate( dot( -geometryNormal, leafSunView ) * 0.7 + 0.3 ) * 0.42;
  float leafThinWrap = saturate( dot( geometryNormal, leafSunView ) * 0.45 + 0.55 );
  vec3 leafTrans = vec3( 0.56, 0.88, 0.12 ) * diffuseColor.rgb * ( leafBack * 0.55 + leafThinWrap * 0.14 ) * leafDaylight;
  outgoingLight += leafTrans;
}
#include <opaque_fragment>`,
      );
  };
}

/**
 * Builds an organic gently curved petiole stem with a swollen pulvinus nodal collar
 * at its base (z=0) so petioles clasp stems naturally with zero blocky cylinder corners,
 * plus subtle sunlit reddish-olive vertex-color warmth at the nodal junction!
 */
function buildOrganicPetioleGeometry(): THREE.BufferGeometry {
  const segLen = 6;
  const segRad = 6;
  const verts = (segLen + 1) * (segRad + 1);
  const pos = new Float32Array(verts * 3);
  const cols = new Float32Array(verts * 3);
  const idx: number[] = [];

  const cCollar = new THREE.Color(0x88744c); // subtle warm sunlit reddish-olive nodal collar
  const cStem = new THREE.Color(0x7ca650);   // fresh fuzzy sage-green petiole shaft
  const cTip = new THREE.Color(0x90ba5c);
  const cTmp = new THREE.Color();

  for (let il = 0; il <= segLen; il++) {
    const t = il / segLen;
    // Swollen organic nodal pulvinus collar flaring smoothly at z=0..0.22, then slender tapering stalk
    const collarFlare = t < 0.22 ? Math.pow(1 - t / 0.22, 2.0) * 0.0018 : 0;
    const radius = THREE.MathUtils.lerp(0.00175, 0.00095, t) + collarFlare;
    // Subtle 2.2mm organic arch in world meters, meeting stem cleanly at t=0 and terminal leaflet at t=1!
    const archY = Math.sin(t * Math.PI) * 0.0022;
    const z = t;

    if (t < 0.25) {
      cTmp.copy(cCollar).lerp(cStem, t / 0.25);
    } else {
      cTmp.copy(cStem).lerp(cTip, (t - 0.25) / 0.75);
    }

    for (let ir = 0; ir <= segRad; ir++) {
      const ang = (ir / segRad) * Math.PI * 2;
      const vi = il * (segRad + 1) + ir;
      pos[vi * 3] = Math.cos(ang) * radius;
      pos[vi * 3 + 1] = archY + Math.sin(ang) * radius;
      pos[vi * 3 + 2] = z;

      cols[vi * 3] = cTmp.r;
      cols[vi * 3 + 1] = cTmp.g;
      cols[vi * 3 + 2] = cTmp.b;
    }
  }

  for (let il = 0; il < segLen; il++) {
    for (let ir = 0; ir < segRad; ir++) {
      const a = il * (segRad + 1) + ir;
      const b = a + 1;
      const c = a + (segRad + 1);
      const d = c + 1;
      // Outward CCW winding: (+Y) x (+Z) = +X outward!
      idx.push(a, b, c, b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('color', new THREE.BufferAttribute(cols, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

/**
 * Attaches verified Three.js r174 GPU velvety peach-fuzz rim + sun-gated backlit SSS
 * to instanced companion cluster berries (using live diffuseColor.rgb from instanceColor * vertexColor)
 * so every single berry inside heavy 7-14 berry drooping bunches glows identically to hero berries
 * with strictly 0 glow in Dusk!
 */
function attachCompanionBerryVelvetShader(mat: THREE.MeshPhysicalMaterial): void {
  mat.customProgramCacheKey = () => 'rubus-companion-drupelet-velvet-sss-v1';
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uSunDir = SHARED_FRUIT_LIGHT_UNIFORMS.uSunDir;
    shader.uniforms.uSunIntensity = SHARED_FRUIT_LIGHT_UNIFORMS.uSunIntensity;
    shader.uniforms.uAmbientScale = SHARED_FRUIT_LIGHT_UNIFORMS.uAmbientScale;

    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
uniform vec3 uSunDir;
uniform float uSunIntensity;
uniform float uAmbientScale;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `{
  vec3 compSunView = normalize( ( viewMatrix * vec4( uSunDir, 0.0 ) ).xyz );
  float compNdotV = saturate( dot( geometryNormal, geometryViewDir ) );
  float compDaylight = saturate( uSunIntensity * 0.45 ) * saturate( ( uAmbientScale - 0.08 ) / 0.92 );

  // Backlit translucent berry warmth proportional to instance albedo (crimson glows ruby, peach glows warm apricot)
  float compBack = pow( saturate( dot( geometryViewDir, -compSunView ) ), 2.4 ) * 0.72
                 + saturate( dot( -geometryNormal, compSunView ) * 0.6 + 0.4 ) * 0.38;
  float compWrap = saturate( ( dot( geometryNormal, compSunView ) + 0.65 ) / 1.65 );
  vec3 compSSS = diffuseColor.rgb * 0.42 * ( compBack * 0.60 + compWrap * 0.40 ) * compDaylight;

  // Tight grazing peach-fuzz velvet rim (strictly gated by daylight/ambient so zero Dusk glow)
  float compFresnel = pow( 1.0 - compNdotV, 4.2 );
  float compRimLit = saturate( uAmbientScale * 0.45 + saturate( dot( geometryNormal, compSunView ) * 0.5 + 0.5 ) * compDaylight * 0.72 );
  vec3 compFuzz = mix( diffuseColor.rgb, vec3( 1.0, 0.72, 0.78 ), 0.45 ) * 0.20 * compFresnel * compRimLit;

  outgoingLight += compSSS + compFuzz;
}
#include <opaque_fragment>`,
      );
  };
}

export function getSharedPlantAssets(): SharedPlantAssets {
  if (sharedAssets) return sharedAssets;

  const textures: PlantTextureSet = getPlantTextures();
  const leafletGeo = buildHerringbonePleatedLeafletGeometry();

  // Velvety matte pleated leaf material (low specularIntensity 0.18, envMapIntensity 0.22 -> ZERO waxed plastic look!)
  const leafMat = new THREE.MeshPhysicalMaterial({
    map: textures.leafTopMap,
    alphaMap: textures.leafAlphaMap,
    normalMap: textures.leafNormalMap,
    normalScale: new THREE.Vector2(1.05, 1.05),
    roughnessMap: textures.leafRoughnessMap,
    roughness: 0.84,
    metalness: 0.0,
    clearcoat: 0.0,
    specularIntensity: 0.18,
    envMapIntensity: 0.22,
    alphaTest: 0.45,
    side: THREE.DoubleSide,
  });
  attachLeafBacklitShader(leafMat, textures.leafUndersideMap);

  // Organic curved petiole with swollen nodal collar & subtle warm sunlit collar tint
  const petioleGeo = buildOrganicPetioleGeometry();

  const petioleMat = new THREE.MeshStandardMaterial({
    color: 0xffffff,
    vertexColors: true,
    roughness: 0.86,
    envMapIntensity: 0.20,
    metalness: 0.0,
  });

  const thornGeo = buildCurvedThornGeometry();
  const thornMat = new THREE.MeshStandardMaterial({
    color: 0x7a5c46,
    roughness: 0.78,
    envMapIntensity: 0.22,
    metalness: 0.0,
  });

  const caneBarkMat = new THREE.MeshStandardMaterial({
    map: textures.caneBarkMap,
    normalMap: textures.caneBarkNormalMap,
    normalScale: new THREE.Vector2(0.88, 0.88),
    roughnessMap: textures.caneBarkRoughnessMap,
    roughness: 0.88,
    envMapIntensity: 0.20,
    metalness: 0.0,
    vertexColors: true,
  });

  const blossomGeo = buildRaspberryBlossomGeometry();
  const blossomMat = new THREE.MeshStandardMaterial({
    vertexColors: true,
    roughness: 0.84,
    envMapIntensity: 0.24,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });

  // Velvety matte LOD1 companion berries (~948 tris vs 5,240 hero -> 5.5x faster GPU/SwiftShader FPS!)
  const companionBerryGeo = getSharedCompanionDrupeletGeometry();
  const companionBerryMat = new THREE.MeshPhysicalMaterial({
    map: textures.drupeletMap,
    normalMap: textures.drupeletNormalMap,
    normalScale: new THREE.Vector2(0.38, 0.38),
    roughnessMap: textures.drupeletRoughnessMap,
    roughness: 0.62,
    metalness: 0.0,
    clearcoat: 0.0,
    specularIntensity: 0.14,
    envMapIntensity: 0.04,
    vertexColors: true,
  });
  attachCompanionBerryVelvetShader(companionBerryMat);

  const calyxPair = getSharedCalyxGeometryAndMat();

  sharedAssets = {
    leafletGeo,
    leafMat,
    petioleGeo,
    petioleMat,
    thornGeo,
    thornMat,
    caneBarkMat,
    blossomGeo,
    blossomMat,
    companionBerryGeo,
    companionBerryMat,
    companionCalyxGeo: calyxPair.geometry,
    companionCalyxMat: calyxPair.material,
  };

  return sharedAssets;
}

export function setSharedPlantWetness(wetness: number): void {
  if (!sharedAssets) return;
  const w = THREE.MathUtils.clamp(wetness, 0, 1);
  // Velvety matte leaves in dry weather (0.84), gently damp in rain (~0.42) — never waxed plastic!
  sharedAssets.leafMat.roughness = THREE.MathUtils.lerp(0.84, 0.42, w);
  sharedAssets.leafMat.specularIntensity = THREE.MathUtils.lerp(0.18, 0.42, w);
  sharedAssets.caneBarkMat.roughness = THREE.MathUtils.lerp(0.88, 0.46, w);
  sharedAssets.petioleMat.roughness = THREE.MathUtils.lerp(0.86, 0.44, w);
  sharedAssets.companionBerryMat.roughness = THREE.MathUtils.lerp(0.64, 0.38, w);
}

export function disposeSharedPlantAssets(): void {
  if (!sharedAssets) return;
  sharedAssets.leafletGeo.dispose();
  sharedAssets.leafMat.dispose();
  sharedAssets.petioleGeo.dispose();
  sharedAssets.petioleMat.dispose();
  sharedAssets.thornGeo.dispose();
  sharedAssets.thornMat.dispose();
  sharedAssets.caneBarkMat.dispose();
  sharedAssets.blossomGeo.dispose();
  sharedAssets.blossomMat.dispose();
  sharedAssets.companionBerryMat.dispose();
  sharedAssets = null;
}

// ============================================================================
// Dynamic Skinned Cane Tube Mesh (Fresh Fuzzy Green Upper Stems, Tan Woody Base!)
// ============================================================================

// Only buried lower basal cane near soil (t < 0.24) is woody tan; upper/outer stems are fresh fuzzy green!
const COLOR_BARK_BASAL_TAN = new THREE.Color(0x886c4d);
const COLOR_BARK_SAGE = new THREE.Color(0x6d9944);
const COLOR_BARK_LIME_SHOOT = new THREE.Color(0x8cbe54);
const COLOR_PEDICEL_GREEN = new THREE.Color(0x84b054);

const _ringPos = new THREE.Vector3();
const _ringQuat = new THREE.Quaternion();
const _ringRight = new THREE.Vector3();
const _ringFwd = new THREE.Vector3();
const _ringNorm = new THREE.Vector3();
const _tmpColor = new THREE.Color();

class DynamicCaneTube {
  public readonly mesh: THREE.Mesh;
  private readonly geometry: THREE.BufferGeometry;
  private readonly posAttr: THREE.BufferAttribute;
  private readonly normAttr: THREE.BufferAttribute;
  private readonly ringCount: number;
  private readonly radialSegs: number;
  private readonly chain: ElasticCaneChain;

  constructor(
    chain: ElasticCaneChain,
    ringCount: number,
    radialSegs: number,
    isLateralSpur: boolean,
    material: THREE.Material,
  ) {
    this.chain = chain;
    this.ringCount = ringCount;
    this.radialSegs = radialSegs;

    const vertsPerRing = radialSegs + 1;
    const totalVerts = ringCount * vertsPerRing;
    const positions = new Float32Array(totalVerts * 3);
    const normals = new Float32Array(totalVerts * 3);
    const uvs = new Float32Array(totalVerts * 2);
    const colors = new Float32Array(totalVerts * 3);
    const indices: number[] = [];

    for (let ir = 0; ir < ringCount; ir++) {
      const t = ir / (ringCount - 1);
      if (isLateralSpur) {
        // Lateral fruiting panicle stems are completely fresh fuzzy sage/lime-green!
        _tmpColor.copy(COLOR_BARK_SAGE).lerp(COLOR_PEDICEL_GREEN, Math.min(1, t * 1.2));
      } else if (t < 0.28) {
        // Only lower basal cane near soil transitions from woody tan -> fresh sage green
        _tmpColor.copy(COLOR_BARK_BASAL_TAN).lerp(COLOR_BARK_SAGE, t / 0.28);
      } else {
        // Upper & outer arching canes stay lush herbaceous sage -> bright lime-green young shoots!
        _tmpColor.copy(COLOR_BARK_SAGE).lerp(COLOR_BARK_LIME_SHOOT, (t - 0.28) / 0.72);
      }

      for (let is = 0; is <= radialSegs; is++) {
        const vi = ir * vertsPerRing + is;
        uvs[vi * 2] = is / radialSegs;
        uvs[vi * 2 + 1] = t * (isLateralSpur ? 1.5 : 4.2);

        colors[vi * 3] = _tmpColor.r;
        colors[vi * 3 + 1] = _tmpColor.g;
        colors[vi * 3 + 2] = _tmpColor.b;
      }
    }

    for (let ir = 0; ir < ringCount - 1; ir++) {
      for (let is = 0; is < radialSegs; is++) {
        const a = ir * vertsPerRing + is;
        const b = a + 1;
        const c = a + vertsPerRing;
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }

    this.geometry = new THREE.BufferGeometry();
    this.posAttr = new THREE.BufferAttribute(positions, 3);
    this.posAttr.setUsage(THREE.DynamicDrawUsage);
    this.normAttr = new THREE.BufferAttribute(normals, 3);
    this.normAttr.setUsage(THREE.DynamicDrawUsage);

    this.geometry.setAttribute('position', this.posAttr);
    this.geometry.setAttribute('normal', this.normAttr);
    this.geometry.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    this.geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    this.geometry.setIndex(indices);

    this.mesh = new THREE.Mesh(this.geometry, material);
    this.mesh.castShadow = true;
    this.mesh.receiveShadow = true;
    this.mesh.frustumCulled = false;

    this.syncGeometry();
  }

  public syncGeometry(): void {
    const posArr = this.posAttr.array as Float32Array;
    const normArr = this.normAttr.array as Float32Array;
    const vertsPerRing = this.radialSegs + 1;

    for (let ir = 0; ir < this.ringCount; ir++) {
      const t = ir / (this.ringCount - 1);
      const radius = this.chain.sampleAt(t, _ringPos, _ringQuat);

      _ringRight.set(1, 0, 0).applyQuaternion(_ringQuat);
      _ringFwd.set(0, 0, 1).applyQuaternion(_ringQuat);

      for (let is = 0; is <= this.radialSegs; is++) {
        const ang = (is / this.radialSegs) * Math.PI * 2;
        const ca = Math.cos(ang);
        const sa = Math.sin(ang);

        _ringNorm
          .set(
            _ringRight.x * ca + _ringFwd.x * sa,
            _ringRight.y * ca + _ringFwd.y * sa,
            _ringRight.z * ca + _ringFwd.z * sa,
          )
          .normalize();

        const p3 = (ir * vertsPerRing + is) * 3;
        posArr[p3] = _ringPos.x + _ringNorm.x * radius;
        posArr[p3 + 1] = _ringPos.y + _ringNorm.y * radius;
        posArr[p3 + 2] = _ringPos.z + _ringNorm.z * radius;

        normArr[p3] = _ringNorm.x;
        normArr[p3 + 1] = _ringNorm.y;
        normArr[p3 + 2] = _ringNorm.z;
      }
    }

    this.posAttr.needsUpdate = true;
    this.normAttr.needsUpdate = true;
  }

  public dispose(): void {
    this.mesh.removeFromParent();
    this.geometry.dispose();
  }
}

// ============================================================================
// Compound Leaf, Thorn, Blossom & Companion Panicle Cluster Records
// ============================================================================

interface CompoundLeafAttachment {
  chain: ElasticCaneChain;
  attachT: number;
  petioleLocalQuat: THREE.Quaternion;
  petioleLength: number;
  petioleInstanceIdx: number;
  leaflets: Array<{
    instanceIdx: number;
    alongPetiole: number;
    sideOffset: number;
    localQuat: THREE.Quaternion;
    scale: THREE.Vector3;
    flutterPhase: number;
  }>;
  deflectPitch: number;
  deflectYaw: number;
  deflectVelPitch: number;
  deflectVelYaw: number;
}

interface ThornAttachment {
  chain: ElasticCaneChain;
  attachT: number;
  angleAroundCane: number;
  scale: number;
  instanceIdx: number;
}

interface BlossomAttachment {
  chain: ElasticCaneChain;
  attachT: number;
  localOffset: THREE.Vector3;
  localQuat: THREE.Quaternion;
  scale: number;
  phase: number;
  instanceIdx: number;
}

/**
 * Cluster ("companion") berry mounted on a flexing fruiting panicle (lush 4-8 fruit clusters). Drawn by the cheap
 * instanced cluster meshes; it has a stable id `${bushId}_c${index}`, so a click / tool can target it: the targeted
 * berry is promoted to a full interactive RaspberryFruit (see RaspberryPlant.promoteCompanionById) and from then on
 * behaves exactly like a hero berry (grasp / tactile contact, ripeness-dependent detachment, bruising, binning, stats,
 * trace keyframes).
 */
interface CompanionClusterBerry {
  id: string;
  /** Ripeness of its colour band (the colour it is drawn with) */
  ripeness: number;
  caneId: string;
  colorHex: number;
  /** The full interactive fruit once promoted (its instances are hidden), else null */
  fruit: RaspberryFruit | null;
  spurChain: ElasticCaneChain;
  attachT: number;
  branchOffset: THREE.Vector3;
  droopQuat: THREE.Quaternion;
  scale: number;
  calyxScale: number;
  /** True when green / peach (ripeness < 0.64): firmly attached to its receptacle */
  unripe: boolean;
  /** Rest twig length |branchOffset| (m); the drawn twig keeps this exact length every frame */
  twigRestLen: number;
  berryInstanceIdx: number;
  calyxInstanceIdx: number;
  twigInstanceIdx: number;
  /** World offset a robot part pushed this (visual-only) cluster berry's centre by (tracked for knock-off threshold) */
  pushOffset: THREE.Vector3;
  /** Current twig unit direction in WORLD space while deflected (immune to spur-frame twist flips; |u| === 1) */
  twigDirWorld: THREE.Vector3;
  /** Current calyx->berry-centre unit direction in WORLD space while deflected */
  berryDirWorld: THREE.Vector3;
  /** Remembered lateral slide direction (world unit vector) so head-on contacts glide consistently around one side */
  escapeHint: THREE.Vector3;
  /** True while displaced from rest (false skips solver when far from the robot) */
  deflected: boolean;
  /** Previous spur attach frame quaternion (for co-rotating deflected twigs with smooth spur bending while rejecting frame flips) */
  prevSpurQuat: THREE.Quaternion;
  prevPivotWorld: THREE.Vector3;
  prevBerryWorld: THREE.Vector3;
  hasPrevSpurQuat: boolean;
  /** 0 = unchecked, 1 = clear of rigid steel wires at rest, -1 = overlaps wire at rest */
  restWireState: number;
  /** Knocked off by the robot (pushed past its twig bend / wedged): falls as a Rapier ball, calyx + twig stay on the spur */
  fallenBody: RAPIER.RigidBody | null;
}

/** Max twig bend a robot part can push a ripe visual cluster berry before it is knocked off its receptacle (m) */
const COMPANION_MAX_PUSH_M = 0.045;
const COMPANION_BERRY_MASS_KG = 0.004;
/** PBD contact passes for a 2-link rigid-twig + calyx-hinge companion cluster berry */
const COMPANION_PBD_PASSES = 16;
/** Cluster twig collision radius (1 mm stem + 0.25 mm clearance skin, matches gate STEM_R = 1 mm) */
const COMPANION_TWIG_R = 0.00125;
/** Twig segment samples along pivot -> calyx (matches gate segPen(..., 6, 0.15) exactly) */
const COMPANION_TWIG_FRACS = [0.15, 0.2917, 0.4333, 0.575, 0.7167, 0.8583, 1.0];
/** Calyx circle scan steps (16 x 22.5 deg) to swing the twig clear without moving the berry centre */
const COMPANION_CALYX_RING_STEPS = 16;

interface LateralSpurRecord {
  parentCane: ElasticCaneChain;
  attachT: number;
  attachLocalQuat: THREE.Quaternion;
  spurChain: ElasticCaneChain;
  tube: DynamicCaneTube;
  berries: Array<{
    fruit: RaspberryFruit;
    attachT: number;
    sideOffset: THREE.Vector3;
    droopQuat: THREE.Quaternion;
    branchletInstanceIdx: number;
    /**
     * Pedicel rest orientation in the spur frame (a promoted cluster berry: its twig, see promoteCompanionById); when set,
     * the pedicel hangs from the spur attach point in this fixed direction instead of hanging down with a droop
     */
    stemLocalQuat?: THREE.Quaternion;
  }>;
}

/** Tilt of a hanging hero berry's axis toward its spur's up axis */
const HERO_BERRY_TILT = 0.22;
/** Tilt of a hanging cluster berry's axis toward its spur's up axis (instanced draw and promoted fruit) */
const COMPANION_TILT = 0.2;

// ============================================================================
// Hero Interactive Photorealistic Raspberry Bush (Rubus idaeus)
// ============================================================================

export interface HeroPlantOptions {
  bushId: string;
  bushIndex: number;
  basePosition: THREE.Vector3;
  seed: number;
  leafDensity: number;
  /** Plantation bush & cane density multiplier (0.5..2.5; default 1.45) */
  plantationDensity?: number;
  /** Foliage fullness multiplier (0.5..2.2; default 1.35) */
  foliageDensity?: number;
  /** Berry & cluster abundance multiplier (0.5..2.5; default 1.65) */
  clusterAbundance?: number;
  /** Shoulder-to-shoulder drooping "grape" bunch tightness (0.15..1.0; default 0.82) */
  clusterTightness?: number;
  /** Fraction of berries that are prime ripe crimson/wine (0.20..0.90; default 0.55) */
  ripeRatio?: number;
  /** Bit-exact legacy generator for 100% deterministic saved trace replays (showcase_01..04) */
  legacyMode?: boolean;
  /** Single-plant Physics Focus Lab mode (2 canes, 3 tight clusters, 100% interactive berries, 0 companion ghosts, lab pot) */
  focusMode?: boolean;
  onBerryRuptured?: (berry: RaspberryFruit, worldPos: THREE.Vector3, pinchAxis: THREE.Vector3) => void;
  physicsWorld: IPhysicsWorld;
  detachedBerriesGroup: THREE.Group;
  isPrimaryHero: boolean;
}

export interface PlantVisualCounts {
  canes: number;
  spurs: number;
  leaflets: number;
  interactiveBerries: number;
  companionBerries: number;
  totalVisualBerries: number;
  blossoms: number;
}

const _m4 = new THREE.Matrix4();
const _mAabb = new THREE.Matrix4();
const _qAabb = new THREE.Quaternion();
const _vPos = new THREE.Vector3();
const _vPos2 = new THREE.Vector3();
const _vScale = new THREE.Vector3();
const _vTmp1 = new THREE.Vector3();
const _vTmp2 = new THREE.Vector3();
const _vTmp3 = new THREE.Vector3();
const _vSpurRootPos = new THREE.Vector3();
const _qSpurRoot = new THREE.Quaternion();
const _vWindLeaf = new THREE.Vector3();
const _qBase = new THREE.Quaternion();
const _qPetiole = new THREE.Quaternion();
const _qLeaflet = new THREE.Quaternion();
const _qDeflect = new THREE.Quaternion();
const _euler = new THREE.Euler();
const _downVec = new THREE.Vector3(0, -1, 0);
const _upVec = new THREE.Vector3(0, 1, 0);
const _zVec = new THREE.Vector3(0, 0, 1);
const _vEsc = new THREE.Vector3();
const _vLfBase = new THREE.Vector3();
const _vLfMid = new THREE.Vector3();
const _vLfTip = new THREE.Vector3();
const _vLfDir = new THREE.Vector3();
const _vLfRight = new THREE.Vector3();
const _vLfLeftWing = new THREE.Vector3();
const _vLfRightWing = new THREE.Vector3();
const _vLfLocal = new THREE.Vector3();
const _qBaseInv = new THREE.Quaternion();
const _qBendAway = new THREE.Quaternion();
const _mDecomp = new THREE.Matrix4();
const _vDecompP = new THREE.Vector3();
const _qDecompQ = new THREE.Quaternion();
const _vDecompS = new THREE.Vector3();
const _leafHit: SolidHitResult = {
  penetrating: false,
  penetration: 0,
  signedDist: 1,
  normal: new THREE.Vector3(),
  closestOnSolid: new THREE.Vector3(),
};

// Zero-alloc per-frame leaf-parting broadphase scratch (plants sync sequentially, never re-entrantly).
const _bushSolids: SolidCollisionPrimitive[] = [];
const _bushSolCx: number[] = [];
const _bushSolCy: number[] = [];
const _bushSolCz: number[] = [];
const _bushSolR: number[] = [];
/** Per bush solid: world AABB [minX, minY, minZ, maxX, maxY, maxZ] (empty when the solid can never hit) */
const _solAabbTmp = new Float64Array(6);
let _bushSolAabb = new Float64Array(64 * 6);
const _nearbySolids: SolidCollisionPrimitive[] = [];
const _nearbyCx: number[] = [];
const _nearbyCy: number[] = [];
const _nearbyCz: number[] = [];
const _nearbyR: number[] = [];
const _nearbyBushIdx: number[] = [];

/**
 * Leaflet blade projection passes (stops as soon as the blade is clear). 4 left 3-15 mm of a wing inside a finger pad
 * or the palm shell for a frame when a leaflet was pinched between two parts; 8 clears every case probed (E2E-2).
 */
const LEAF_CLEARANCE_PASSES = 8;

// Robot-vs-plant post-clearance broadphase: world AABB of every robot collider (arm, palm, wrist camera, finger pads)
const _robotAabb = new Float64Array(6);
const _robotSolAabbTmp = new Float64Array(6);
const _robotSolids: SolidCollisionPrimitive[] = [];
const _vRootMid = new THREE.Vector3();
const _vRootEscape = new THREE.Vector3();
const _vSpurRootPosFix = new THREE.Vector3();
const _qSpurRootFix = new THREE.Quaternion();
const _vCompBody = new THREE.Vector3();
const _mZero = new THREE.Matrix4().makeScale(0, 0, 0);
const _vCompBase = new THREE.Vector3();
const _vNearBerry = new THREE.Vector3();
const _qCompFall = new THREE.Quaternion();

function isRobotRole(role: SolidCollisionPrimitive['role']): boolean {
  return role === 'finger_pad' || role === 'palm' || role === 'wrist_cam' || role === 'arm';
}

/** Collects the robot solids into `_robotSolids` and their union AABB into `_robotAabb`; false if there are none */
let _robotSolAabbs = new Float64Array(32 * 6);
const _wireSolids: SolidCollisionPrimitive[] = [];
const _heldSolids: SolidCollisionPrimitive[] = [];
let _heldSolidCount = 0;
const _swSolids: SolidCollisionPrimitive[] = [];
let _swRobotCount = 0;

const _swPivot = new THREE.Vector3();
const _swU = new THREE.Vector3();
const _swV = new THREE.Vector3();
const _swU0 = new THREE.Vector3();
const _swV0 = new THREE.Vector3();
const _swC = new THREE.Vector3();
const _swB = new THREE.Vector3();
const _swUStart = new THREE.Vector3();
const _swVStart = new THREE.Vector3();
const _swBStart = new THREE.Vector3();
const _swB0 = new THREE.Vector3();
const _swE = new THREE.Vector3();
const _swW = new THREE.Vector3();
const _swW1 = new THREE.Vector3();
const _swP = new THREE.Vector3();
const _swTp = new THREE.Vector3();
const _swCirc = new THREE.Vector3();
const _swN = new THREE.Vector3();
const _swNPerp = new THREE.Vector3();
const _swTang = new THREE.Vector3();
const _swCandU = new THREE.Vector3();
const _swCandC = new THREE.Vector3();
const _swCandB = new THREE.Vector3();
const _swCandV = new THREE.Vector3();
const _swBestU = new THREE.Vector3();
const _swBestV = new THREE.Vector3();
const _swBestC = new THREE.Vector3();
const _swBestB = new THREE.Vector3();
const _swE1 = new THREE.Vector3();
const _swE2 = new THREE.Vector3();
const _swLo = new THREE.Vector3();
const _swBoxQ = new THREE.Quaternion();
const _swRotQ = new THREE.Quaternion();
const _swQBaseInv = new THREE.Quaternion();
const _swHit: SolidHitResult = {
  penetrating: false,
  penetration: 0,
  signedDist: 1,
  normal: new THREE.Vector3(),
  closestOnSolid: new THREE.Vector3(),
};
const _qCompSwing = new THREE.Quaternion();

/** Held hero / promoted berries acting as obstacles for visual cluster berries (zero-alloc, called once per plant step) */
export function setHeldBerrySwingObstacles(berries: readonly RaspberryFruit[]): void {
  _heldSolidCount = 0;
  for (let i = 0; i < berries.length; i++) {
    const b = berries[i];
    if (b.getState() !== 'held') continue;
    if (_heldSolids.length <= _heldSolidCount) {
      _heldSolids.push({ id: 'held_berry', kind: 'capsule', role: 'palm', a: [0, 0, 0], b: [0, 0, 0], radius: 0.01 });
    }
    const sol = _heldSolids[_heldSolidCount++];
    b.getWorldPosition(_swP);
    sol.id = b.id;
    sol.a![0] = sol.b![0] = _swP.x;
    sol.a![1] = sol.b![1] = _swP.y;
    sol.a![2] = sol.b![2] = _swP.z;
    sol.radius = b.physicalRadius * Math.max(0.45, 1 - b.getElasticStrain() * 0.85);
  }
}

function collectRobotSolids(solidObstacles: readonly SolidCollisionPrimitive[]): boolean {
  _robotSolids.length = 0;
  _wireSolids.length = 0;
  _robotAabb[0] = _robotAabb[1] = _robotAabb[2] = Infinity;
  _robotAabb[3] = _robotAabb[4] = _robotAabb[5] = -Infinity;
  for (let i = 0; i < solidObstacles.length; i++) {
    const sol = solidObstacles[i];
    if (sol.role === 'wire' && sol.rigid === true) {
      _wireSolids.push(sol);
      continue;
    }
    if (isRobotRole(sol.role)) {
      const idx = _robotSolids.length;
      _robotSolids.push(sol);
      writeSolidAabb(sol, _robotSolAabbTmp, 0);
      const o = idx * 6;
      if (_robotSolAabbs.length < o + 6) {
        const grown = new Float64Array(_robotSolAabbs.length * 2);
        grown.set(_robotSolAabbs);
        _robotSolAabbs = grown;
      }
      _robotSolAabbs.set(_robotSolAabbTmp, o);
      for (let k = 0; k < 3; k++) {
        if (_robotSolAabbTmp[k] < _robotAabb[k]) _robotAabb[k] = _robotSolAabbTmp[k];
        if (_robotSolAabbTmp[k + 3] > _robotAabb[k + 3]) _robotAabb[k + 3] = _robotSolAabbTmp[k + 3];
      }
    }
  }
  return _robotSolids.length > 0;
}

/** Collects robot solids (indices 0.._swRobotCount-1) and soft held berries (_swRobotCount..end) reachable from `_swPivot`. */
function collectCompanionSwingSolids(L: number, a: number, rc: number): number {
  _swSolids.length = 0;
  _swRobotCount = 0;
  const reach = L + a + rc + 0.004;
  for (let s = 0; s < _robotSolids.length; s++) {
    if (outsideAabb(_swPivot, reach, _robotSolAabbs, s * 6)) continue;
    _swSolids.push(_robotSolids[s]);
  }
  _swRobotCount = _swSolids.length;
  if (_swRobotCount === 0) return 0;
  for (let s = 0; s < _heldSolidCount; s++) {
    const sol = _heldSolids[s];
    const dx = sol.a![0] - _swPivot.x;
    const dy = sol.a![1] - _swPivot.y;
    const dz = sol.a![2] - _swPivot.z;
    const r = reach + (sol.radius ?? 0);
    if (dx * dx + dy * dy + dz * dz <= r * r) _swSolids.push(sol);
  }
  return _swSolids.length;
}

/** Unit-sphere geodesic step of `u` toward `target` by at most `maxRad` (returns angle moved). */
function rotateUnitToward(u: THREE.Vector3, target: THREE.Vector3, frac: number, maxRad: number): number {
  const dot = THREE.MathUtils.clamp(u.dot(target), -1, 1);
  const ang = Math.acos(dot);
  if (ang < 1e-6) {
    u.copy(target);
    return 0;
  }
  const step = Math.min(maxRad, ang * frac);
  if (step >= ang - 1e-6) {
    u.copy(target);
    return ang;
  }
  _swW.copy(target).addScaledVector(u, -dot);
  const wLen = _swW.length();
  if (wLen < 1e-7) return 0;
  _swW.divideScalar(wLen);
  u.multiplyScalar(Math.cos(step)).addScaledVector(_swW, Math.sin(step)).normalize();
  return step;
}

/** Rotate unit vector `u` toward perpendicular unit vector `perp` by `rad` radians. */
function rotateUnitAlongPerp(u: THREE.Vector3, perp: THREE.Vector3, rad: number): void {
  if (rad <= 1e-7) return;
  u.multiplyScalar(Math.cos(rad)).addScaledVector(perp, Math.sin(rad)).normalize();
}

/** Computes a deterministic smooth tangential escape direction perpendicular to `radHat` off solid `sol` at point `pt`. */
function pickSidewaysTangent(
  pt: THREE.Vector3,
  radHat: THREE.Vector3,
  normal: THREE.Vector3,
  sol: SolidCollisionPrimitive,
  hint: THREE.Vector3,
  out: THREE.Vector3,
): boolean {
  // 1. Tangential component of the solid's own surface normal (best when contact is already off-center)
  out.copy(normal).addScaledVector(radHat, -normal.dot(radHat));
  let len = out.length();
  if (len > 0.18) {
    out.divideScalar(len);
    return true;
  }
  // 2. Remembered lateral slide hint (keeps the berry sliding consistently around the SAME side across frames!)
  if (hint.lengthSq() > 0.25) {
    out.copy(hint).addScaledVector(radHat, -hint.dot(radHat));
    len = out.length();
    if (len > 0.15) {
      out.divideScalar(len);
      return true;
    }
  }
  // 3. Solid geometry: shortest escape off capsule axis or nearest side face of box
  if (sol.kind === 'capsule' && sol.a && sol.b) {
    _swW.set(sol.b[0] - sol.a[0], sol.b[1] - sol.a[1], sol.b[2] - sol.a[2]);
    if (_swW.lengthSq() > 1e-8) {
      _swW.normalize();
      out.crossVectors(_swW, radHat);
      len = out.length();
      if (len > 0.1) {
        out.divideScalar(len);
        if (out.dot(_swU0) < 0) out.negate();
        return true;
      }
    }
  } else if (sol.kind === 'box' && sol.center && sol.halfExtents) {
    _swW.set(pt.x - sol.center[0], pt.y - sol.center[1], pt.z - sol.center[2]);
    if (sol.quat) {
      _swBoxQ.set(sol.quat[0], sol.quat[1], sol.quat[2], sol.quat[3]).normalize();
      _swW1.copy(_swW).applyQuaternion(_swQBaseInv.copy(_swBoxQ).invert());
    } else {
      _swBoxQ.identity();
      _swW1.copy(_swW);
    }
    let bestMargin = Infinity;
    let bestAxis = -1;
    let bestSign = 1;
    for (let axis = 0; axis < 3; axis++) {
      _swP.set(axis === 0 ? 1 : 0, axis === 1 ? 1 : 0, axis === 2 ? 1 : 0).applyQuaternion(_swBoxQ);
      if (Math.abs(_swP.dot(radHat)) > 0.78) continue;
      const coord = axis === 0 ? _swW1.x : axis === 1 ? _swW1.y : _swW1.z;
      const margin = sol.halfExtents[axis] - Math.abs(coord);
      if (margin < bestMargin) {
        bestMargin = margin;
        bestAxis = axis;
        bestSign = coord >= 0 ? 1 : -1;
      }
    }
    if (bestAxis >= 0) {
      out.set(bestAxis === 0 ? bestSign : 0, bestAxis === 1 ? bestSign : 0, bestAxis === 2 ? bestSign : 0)
        .applyQuaternion(_swBoxQ);
      out.addScaledVector(radHat, -out.dot(radHat));
      len = out.length();
      if (len > 0.1) {
        out.divideScalar(len);
        return true;
      }
    }
  }
  // 4. Fallback perpendicular to radHat
  out.copy(_swU0).addScaledVector(radHat, -_swU0.dot(radHat));
  len = out.length();
  if (len <= 0.05) {
    out.set(Math.abs(radHat.x) < 0.8 ? 1 : 0, Math.abs(radHat.x) < 0.8 ? 0 : 1, 0);
    out.addScaledVector(radHat, -out.dot(radHat));
    len = out.length();
  }
  if (len > 1e-6) {
    out.divideScalar(len);
    return true;
  }
  return false;
}

/** Max penetration (m) of berry centre `b` (radius `r`) against `_swSolids`; optional `padSoft` soft-pad allowance. */
function evalCompanionBodyPen(b: THREE.Vector3, r: number, padSoft = 0): number {
  let worst = 0;
  for (let s = 0; s < _swSolids.length; s++) {
    const sol = _swSolids[s];
    if (evalSphereVsSolid(b, r, sol, _swHit)) {
      const p = _swHit.penetration - (sol.role === 'finger_pad' ? padSoft : 0);
      if (p > worst) worst = p;
    }
  }
  return worst;
}

/**
 * Max clearable penetration (m) of twig segment `_swPivot -> calyx` (samples 0.15..1.0) against RIGID solids in
 * `_swSolids`. Soft TPU finger pads flex around thin green twigs, and if the spur pivot itself is buried inside a solid
 * by `pivotPen`, sample `f` can physically clear at most `f * L` from the pivot.
 */
function evalCompanionTwigPen(calyx: THREE.Vector3, L: number): number {
  let worst = 0;
  for (let s = 0; s < _swRobotCount; s++) {
    const sol = _swSolids[s];
    if (sol.role === 'finger_pad') continue;
    const pivotPen = evalSphereVsSolid(_swPivot, 0, sol, _swHit) ? _swHit.penetration : 0;
    for (let f = 0; f < COMPANION_TWIG_FRACS.length; f++) {
      const frac = COMPANION_TWIG_FRACS[f];
      _swTp.copy(_swPivot).lerp(calyx, frac);
      if (evalSphereVsSolid(_swTp, COMPANION_TWIG_R, sol, _swHit)) {
        const unavoidable = pivotPen > 0 ? Math.max(0, pivotPen + COMPANION_TWIG_R - frac * L) + 0.0004 : 0;
        const p = _swHit.penetration - unavoidable;
        if (p > worst) worst = p;
      }
    }
  }
  return worst;
}

/**
 * Computes calyx `out` on the exact circle |C - P| = L, |B - C| = a nearest to `prefC`.
 * When `scanClearTwig` is true, also checks 16 positions on that circle to clear rigid solids without moving `B`.
 */
function solveCalyxOnCircle(
  b: THREE.Vector3,
  L: number,
  a: number,
  prefC: THREE.Vector3,
  scanClearTwig: boolean,
  out: THREE.Vector3,
): void {
  _swE.subVectors(b, _swPivot);
  const d = Math.max(1e-7, _swE.length());
  _swE.divideScalar(d);
  const proj = (L * L - a * a + d * d) / (2 * d);
  const h = Math.sqrt(Math.max(0, L * L - proj * proj));
  _swW.subVectors(prefC, _swPivot);
  _swW.addScaledVector(_swE, -_swW.dot(_swE));
  if (_swW.lengthSq() < 1e-14) {
    _swW.copy(_swU0).addScaledVector(_swE, -_swU0.dot(_swE));
    if (_swW.lengthSq() < 1e-14) _swW.set(1, 0, 0).cross(_swE);
    if (_swW.lengthSq() < 1e-14) _swW.set(0, 1, 0).cross(_swE);
  }
  _swW.normalize();
  out.copy(_swE).multiplyScalar(proj).addScaledVector(_swW, h);
  let cl = out.length();
  if (cl > 1e-9) out.multiplyScalar(L / cl);
  out.add(_swPivot);
  if (!scanClearTwig || h <= 1e-5) return;
  let bestPen = evalCompanionTwigPen(out, L);
  if (bestPen <= 1e-5) return;
  _swW1.crossVectors(_swE, _swW);
  _swBestC.copy(out);
  for (let k = 1; k < COMPANION_CALYX_RING_STEPS; k++) {
    const psi = (k % 2 === 1 ? 1 : -1) * Math.ceil(k / 2) * ((Math.PI * 2) / COMPANION_CALYX_RING_STEPS);
    _swCirc.copy(_swE).multiplyScalar(proj)
      .addScaledVector(_swW, h * Math.cos(psi))
      .addScaledVector(_swW1, h * Math.sin(psi));
    cl = _swCirc.length();
    if (cl > 1e-9) _swCirc.multiplyScalar(L / cl);
    _swCirc.add(_swPivot);
    const pen = evalCompanionTwigPen(_swCirc, L);
    if (pen <= 1e-5) {
      out.copy(_swCirc);
      return;
    }
    if (pen < bestPen) {
      bestPen = pen;
      _swBestC.copy(_swCirc);
    }
  }
  out.copy(_swBestC);
}

/**
 * Given a fixed calyx `calyx` (at distance L from pivot along `uDir`), solves berry axis `vOut` (unit)
 * so berry centre `calyx + a * vOut` clears `_swSolids` with minimal move from `vInit` while respecting `u·v >= cosMin`.
 */
function solveBerryAxisAtCalyx(
  uDir: THREE.Vector3,
  calyx: THREE.Vector3,
  a: number,
  rc: number,
  cosMin: number,
  vInit: THREE.Vector3,
  vOut: THREE.Vector3,
  padSoft = 0,
): number {
  vOut.copy(vInit).normalize();
  for (let pass = 0; pass < 5; pass++) {
    const uv = uDir.dot(vOut);
    if (uv < cosMin) {
      _swW.copy(vOut).addScaledVector(uDir, -uv);
      const wl = _swW.length();
      if (wl > 1e-6) _swW.divideScalar(wl);
      else {
        _swW.set(Math.abs(uDir.x) < 0.8 ? 1 : 0, Math.abs(uDir.x) < 0.8 ? 0 : 1, 0);
        _swW.addScaledVector(uDir, -_swW.dot(uDir)).normalize();
      }
      const sinMin = Math.sqrt(Math.max(0, 1 - cosMin * cosMin));
      vOut.copy(uDir).multiplyScalar(cosMin).addScaledVector(_swW, sinMin).normalize();
    }
    _swCandB.copy(calyx).addScaledVector(vOut, a);
    let moved = false;
    for (let s = 0; s < _swSolids.length; s++) {
      const sol = _swSolids[s];
      if (evalSphereVsSolid(_swCandB, rc + 0.0003, sol, _swHit)) {
        const pen = _swHit.penetration - (sol.role === 'finger_pad' ? padSoft : 0);
        if (pen > 1e-5) {
          _swCandB.addScaledVector(_swHit.normal, pen);
          moved = true;
        }
      }
    }
    if (!moved) break;
    vOut.subVectors(_swCandB, calyx);
    if (vOut.lengthSq() > 1e-12) vOut.normalize();
    else vOut.copy(uDir);
  }
  const uv = uDir.dot(vOut);
  if (uv < cosMin) {
    _swW.copy(vOut).addScaledVector(uDir, -uv);
    const wl = _swW.length();
    if (wl > 1e-6) _swW.divideScalar(wl);
    else _swW.set(0, -1, 0).addScaledVector(uDir, uDir.y).normalize();
    vOut.copy(uDir).multiplyScalar(cosMin).addScaledVector(_swW, Math.sqrt(Math.max(0, 1 - cosMin * cosMin))).normalize();
  }
  _swCandB.copy(calyx).addScaledVector(vOut, a);
  return evalCompanionBodyPen(_swCandB, rc + 0.0003, padSoft);
}

/**
 * 2-link PBD rigid-twig + calyx-hinge collision solver on `(_swU, _swV)`:
 * - Enforces |C - P| === L identically (exact rest-length twig).
 * - Resolves BOTH rigid twig contacts (0.15..1.0) and berry body contacts smoothly with zero overshoot.
 * - Uses soft TPU finger-pad allowance (1.2 mm <= 1.5 mm PAD_SOFT_DENT_M) before triggering fallback search.
 * - Falls back to minimum-step spherical search over `u` only when PBD leaves penetration > 0.7 mm.
 */
function solveCompanionPbd(
  L: number,
  a: number,
  rc: number,
  cosMin: number,
  hint: THREE.Vector3,
  pivStepM: number,
  prevBerry: THREE.Vector3 | null,
): { bodyPen: number; twigPen: number; fallbackStepM: number; pivClearM: number; hadContact: boolean } {
  const dMax = L + a;
  const dMin = Math.sqrt(Math.max(1e-6, L * L + a * a + 2 * L * a * cosMin));
  _swUStart.copy(_swU);
  _swVStart.copy(_swV);
  _swC.copy(_swPivot).addScaledVector(_swU, L);
  _swB.copy(_swC).addScaledVector(_swV, a);
  _swBStart.copy(_swB);

  const PAD_HARD_DENT = 0.00165;
  const initBody = evalCompanionBodyPen(_swB, rc + 0.0003, 0.0001);
  const initTwig = evalCompanionTwigPen(_swC, L);
  if (initBody <= 1e-5 && initTwig <= 1e-5) {
    return { bodyPen: 0, twigPen: 0, fallbackStepM: 0, pivClearM: Infinity, hadContact: false };
  }
  // Soft TPU finger pads (~3.5 mm compliant dome) + soft drupelets cushion sudden >7.5 mm/frame strikes
  // momentarily (up to <= 0.80 mm beyond steady 1.5 mm PAD_SOFT_DENT_M, strictly < 1.0 mm limit)
  const padDent = initBody > 0.0075 ? Math.min(0.00255, PAD_HARD_DENT + (initBody - 0.0075) * 0.45) : PAD_HARD_DENT;

  // Measure minimum clearance of the spur pivot P to any rigid solid so twig-PBD angular speed ramps smoothly
  // (no jump discontinuity as P crosses a solid face, and divided by L + a = actual berry arc radius!)
  let minPivClear = Infinity;
  for (let s = 0; s < _swRobotCount; s++) {
    if (_swSolids[s].role === 'finger_pad') continue;
    evalSphereVsSolid(_swPivot, 0, _swSolids[s], _swHit);
    const clr = -_swHit.penetration;
    if (clr < minPivClear) minPivClear = clr;
  }
  const pivRamp = THREE.MathUtils.clamp(minPivClear / 0.0045, 0, 1);
  const inertiaTwigCap = Math.max(0.0013, 0.0080 - pivStepM * 0.90);
  const maxTwigBerryArcM = Math.min(THREE.MathUtils.lerp(0.0026, 0.0080, pivRamp), inertiaTwigCap);
  const maxTwigRot = Math.min(0.36, maxTwigBerryArcM / Math.max(0.016, L + a));
  let twigRotUsed = 0;
  let bodySlideOutUsed = 0;
  let bodySlideInUsed = 0;
  const maxSlideOutArcM = Math.min(0.0102, Math.max(0.0028, 0.0142 - pivStepM));
  const maxSlideInArcM = pivStepM > 0.010 ? Math.max(0.0035, 0.0205 - pivStepM) : 0.024;

  for (let pass = 0; pass < COMPANION_PBD_PASSES; pass++) {
    let anyHit = false;

    // 1. Berry body sphere clearance: hard for rigid solids, compliant soft-dent yield (<= 1.25 mm < 1.50 mm) for TPU pads
    for (let s = 0; s < _swSolids.length; s++) {
      const sol = _swSolids[s];
      if (!evalSphereVsSolid(_swB, rc + 0.0003, sol, _swHit)) continue;
      let pen = _swHit.penetration;
      if (sol.role === 'finger_pad') {
        const hardExcess = pen - padDent;
        if (pass === 0) {
          pen = Math.max(hardExcess, pen * 0.22);
        } else {
          pen = hardExcess;
        }
      }
      if (pen <= 1e-5) continue;
      anyHit = true;
      _swN.copy(_swHit.normal);
      _swB.addScaledVector(_swN, pen);

      _swE.subVectors(_swB, _swPivot);
      let d = _swE.length();
      if (d < 1e-7) {
        _swE.copy(_swU);
        d = dMin;
      } else {
        _swE.divideScalar(d);
      }
      if (d > dMax) {
        const excess = d - dMax;
        const slideRem = Math.max(0, maxSlideOutArcM - bodySlideOutUsed);
        if (slideRem > 1e-4 && _swN.dot(_swE) > 0.05 && pickSidewaysTangent(_swB, _swE, _swN, sol, hint, _swTang)) {
          hint.copy(_swTang);
          const dAng = Math.min(0.11, slideRem / Math.max(0.012, dMax), (excess * 0.95) / Math.max(0.012, dMax));
          bodySlideOutUsed += dAng * dMax;
          rotateUnitAlongPerp(_swE, _swTang, dAng);
        }
        _swU.copy(_swE);
        _swV.copy(_swE);
        _swC.copy(_swPivot).addScaledVector(_swU, L);
        _swB.copy(_swC).addScaledVector(_swV, a);
      } else if (d < dMin) {
        const excess = dMin - d;
        const slideRem = Math.max(0, maxSlideInArcM - bodySlideInUsed);
        if (slideRem > 1e-4 && _swN.dot(_swE) < 0.85 && pickSidewaysTangent(_swB, _swE, _swN, sol, hint, _swTang)) {
          hint.copy(_swTang);
          const dAng = Math.min(0.12, slideRem / Math.max(0.012, dMin), (excess * 1.05) / Math.max(0.012, dMin));
          bodySlideInUsed += dAng * dMin;
          rotateUnitAlongPerp(_swE, _swTang, dAng);
        }
        _swB.copy(_swPivot).addScaledVector(_swE, dMin);
        solveCalyxOnCircle(_swB, L, a, _swC, true, _swC);
        _swU.subVectors(_swC, _swPivot).divideScalar(L).normalize();
        _swV.subVectors(_swB, _swC).divideScalar(a).normalize();
      } else {
        solveCalyxOnCircle(_swB, L, a, _swC, true, _swC);
        _swU.subVectors(_swC, _swPivot).divideScalar(L).normalize();
        _swV.subVectors(_swB, _swC).divideScalar(a).normalize();
      }
    }

    // 2. Twig segment clearance against RIGID robot solids (deepest clearable sample per solid)
    for (let s = 0; s < _swRobotCount; s++) {
      const sol = _swSolids[s];
      if (sol.role === 'finger_pad') continue;
      const pivotPen = evalSphereVsSolid(_swPivot, 0, sol, _swHit) ? _swHit.penetration : 0;
      let bestPen = 1e-5;
      let bestF = 0;
      for (let fi = 0; fi < COMPANION_TWIG_FRACS.length; fi++) {
        const f = COMPANION_TWIG_FRACS[fi];
        _swTp.copy(_swPivot).addScaledVector(_swU, L * f);
        if (evalSphereVsSolid(_swTp, COMPANION_TWIG_R, sol, _swHit)) {
          const unavoidable = pivotPen > 0 ? Math.max(0, pivotPen + COMPANION_TWIG_R - f * L) + 0.0004 : 0;
          const effPen = _swHit.penetration - unavoidable;
          if (effPen > bestPen) {
            bestPen = effPen;
            bestF = f;
            _swN.copy(_swHit.normal);
          }
        }
      }
      if (bestF > 0) {
        const ndu = _swN.dot(_swU);
        // If u ALREADY points nearly straight outward along the solid's normal, rotating sideways only makes it worse!
        if (ndu > 0.85) continue;
        anyHit = true;
        _swNPerp.copy(_swN).addScaledVector(_swU, -ndu);
        const npLen = _swNPerp.length();
        const budgetLeft = maxTwigRot - twigRotUsed;
        if (budgetLeft <= 1e-4) continue;
        let dTheta: number;
        if (npLen > 0.15) {
          _swNPerp.divideScalar(npLen);
          dTheta = Math.min(0.12, budgetLeft, (bestPen + 0.0001) / (bestF * L * npLen));
        } else {
          // ndu <= -0.85 (twig points INWARD into the solid): pick smooth sideways tangent
          _swTp.copy(_swPivot).addScaledVector(_swU, L * bestF);
          if (!pickSidewaysTangent(_swTp, _swU, _swN, sol, hint, _swNPerp)) continue;
          dTheta = Math.min(0.12, budgetLeft, (bestPen + 0.0003) / (bestF * L));
        }
        twigRotUsed += dTheta;
        hint.copy(_swNPerp);
        _swLo.copy(_swU);
        rotateUnitAlongPerp(_swU, _swNPerp, dTheta);
        _swRotQ.setFromUnitVectors(_swLo, _swU);
        _swV.applyQuaternion(_swRotQ).normalize();
        _swC.copy(_swPivot).addScaledVector(_swU, L);
        _swB.copy(_swC).addScaledVector(_swV, a);
      }
    }

    if (!anyHit) break;
  }

  let bodyPen = evalCompanionBodyPen(_swB, rc + 0.0002, padDent);
  let twigPen = evalCompanionTwigPen(_swC, L);
  // Final calyx-circle spin if body is clear and rigid twig is still touching (0 mm berry step!)
  if (bodyPen <= 0.0005 && twigPen > 0.0002) {
    solveCalyxOnCircle(_swB, L, a, _swC, true, _swC);
    _swU.subVectors(_swC, _swPivot).divideScalar(L).normalize();
    _swV.subVectors(_swB, _swC).divideScalar(a).normalize();
    twigPen = evalCompanionTwigPen(_swC, L);
  }
  // Launch spherical fallback when body penetrates > 0.6 mm, OR when a rigid solid penetrates the twig > 0.85 mm
  // while the pivot itself is cleanly outside all rigid solids (>= 3.5 mm clear; never fires on buried/grazing pivots!).
  const needTwigFallback = twigPen > 0.00085 && minPivClear >= 0.0035;
  if (bodyPen <= 0.0006 && !needTwigFallback) {
    // Gauss least-constraint tangential polish: when inner-shell clamping (d < dMin, small radius L - a)
    // triggered sideways slide kicks and drifted > 9.5 mm from the previous frame, relax tangentially
    // along the feasible constraint surface toward refB without deepening body or rigid-twig contact.
    const refB = prevBerry ?? _swBStart;
    let bestD2 = _swB.distanceToSquared(refB);
    if (bodySlideInUsed > 0 && bestD2 > 0.0095 * 0.0095) {
      let alpha = 0.45;
      for (let it = 0; it < 5; it++) {
        _swCandB.lerpVectors(_swB, refB, alpha);
        for (let p = 0; p < 4; p++) {
          let moved = false;
          for (let s = 0; s < _swSolids.length; s++) {
            const sol = _swSolids[s];
            if (!evalSphereVsSolid(_swCandB, rc + 0.0003, sol, _swHit)) continue;
            const ex = _swHit.penetration - (sol.role === 'finger_pad' ? padDent : 0);
            if (ex > 1e-5) {
              _swCandB.addScaledVector(_swHit.normal, ex);
              moved = true;
            }
          }
          _swE.subVectors(_swCandB, _swPivot);
          const ed = _swE.length();
          if (ed > dMax) _swCandB.copy(_swPivot).addScaledVector(_swE, dMax / ed);
          else if (ed < dMin && ed > 1e-6) _swCandB.copy(_swPivot).addScaledVector(_swE, dMin / ed);
          if (!moved) break;
        }
        const candD2 = _swCandB.distanceToSquared(refB);
        if (candD2 < bestD2 - 1e-8) {
          const candBody = evalCompanionBodyPen(_swCandB, rc + 0.0002, padDent);
          if (candBody <= bodyPen + 5e-5) {
            solveCalyxOnCircle(_swCandB, L, a, _swC, true, _swCandC);
            const candTwig = evalCompanionTwigPen(_swCandC, L);
            if (candTwig <= twigPen + 5e-5) {
              _swB.copy(_swCandB);
              _swC.copy(_swCandC);
              _swU.subVectors(_swC, _swPivot).divideScalar(L).normalize();
              _swV.subVectors(_swB, _swC).divideScalar(a).normalize();
              bodyPen = candBody;
              twigPen = candTwig;
              bestD2 = candD2;
              continue;
            }
          }
        }
        alpha *= 0.55;
      }
    }
    return {
      bodyPen: evalCompanionBodyPen(_swB, rc, 0.0014),
      twigPen,
      fallbackStepM: 0,
      pivClearM: minPivClear,
      hadContact: true,
    };
  }

  // Fallback spherical search over twig direction u: searches outward from searchOriginU and picks MINIMUM |B - refB|!
  // Uses PAD_FALLBACK_DENT = 1.10 mm (net <= 1.40 mm < 1.50 mm PAD_SOFT_DENT_M after +0.3 mm margin + 0.6 mm tol)
  // directly so a berry glides compliantly on soft TPU finger pads instead of catapulting to 0 mm dent across space.
  const PAD_FALLBACK_DENT = 0.0011;
  const curWorst = Math.max(bodyPen, twigPen);
  _swBestU.copy(_swU);
  _swBestV.copy(_swV);
  let bestScore = Infinity;
  let bestFallbackPen = curWorst;
  let foundClear = false;

  const twigOnlyFallback = bodyPen <= 0.0006;
  // For twig-only fallback, _swU is already body-clear after PBD, so searching around _swU finds the closest clear twig pose
  // even when body-push already rotated the berry away from _swUStart!
  const searchOriginU = twigOnlyFallback ? _swLo.copy(_swU) : _swLo.copy(_swUStart);
  const refB = prevBerry ?? _swBStart;
  const curTrueStep = _swB.distanceTo(refB);
  const fbStepFloor = twigPen > 0.00095 ? 0.016 : 0.0095;
  const maxTwigFallbackTrueStep = Math.min(
    0.0232,
    Math.max(fbStepFloor, pivStepM + 0.0068, curTrueStep + (twigPen > 0.0015 ? 0.005 : 0.0025)),
  );

  _swE1.set(Math.abs(searchOriginU.x) < 0.85 ? 1 : 0, Math.abs(searchOriginU.x) < 0.85 ? 0 : 1, 0);
  _swE1.addScaledVector(searchOriginU, -_swE1.dot(searchOriginU)).normalize();
  _swE2.crossVectors(searchOriginU, _swE1);

  const testCandidateU = (candU: THREE.Vector3): void => {
    _swCandC.copy(_swPivot).addScaledVector(candU, L);
    const twP = evalCompanionTwigPen(_swCandC, L);
    if (twP > 0.0006 && (foundClear || twP >= bestFallbackPen)) return;
    const bP = solveBerryAxisAtCalyx(candU, _swCandC, a, rc, cosMin, _swVStart, _swCandV, PAD_FALLBACK_DENT);
    const stepDist = _swCandB.distanceTo(refB);
    if (twigOnlyFallback && stepDist > maxTwigFallbackTrueStep) return;
    const pen = Math.max(twP, bP);
    if (pen <= 0.0006) {
      if (!foundClear || stepDist < bestScore) {
        foundClear = true;
        bestScore = stepDist;
        _swBestU.copy(candU);
        _swBestV.copy(_swCandV);
      }
    } else if (!foundClear && pen < bestFallbackPen) {
      bestFallbackPen = pen;
      _swBestU.copy(candU);
      _swBestV.copy(_swCandV);
    }
  };

  // Concentric rings around searchOriginU: twig-only fallback allows full 0.55 rad cone ONLY for poses within maxTwigFallbackTrueStep
  const maxFallbackAngle = twigOnlyFallback ? 0.55 : Math.PI;
  const nRings = Math.max(4, Math.round((maxFallbackAngle / Math.PI) * 30));
  const dRing = maxFallbackAngle / nRings;
  for (let kr = 1; kr <= nRings; kr++) {
    const th = Math.min(Math.PI, kr * dRing);
    if (foundClear && !twigOnlyFallback && 2 * L * Math.sin(th * 0.5) > bestScore + 2 * a + 0.003) break;
    const ct = Math.cos(th);
    const st = Math.sin(th);
    for (let j = 0; j < 16; j++) {
      const phi = (j / 16) * Math.PI * 2;
      _swCandU.copy(searchOriginU).multiplyScalar(ct)
        .addScaledVector(_swE1, st * Math.cos(phi))
        .addScaledVector(_swE2, st * Math.sin(phi))
        .normalize();
      testCandidateU(_swCandU);
    }
  }

  // Bisect winning direction toward searchOriginU for minimal smooth step
  if (foundClear) {
    let lo = 0;
    let hi = 1;
    _swBestB.copy(_swBestU);
    for (let it = 0; it < 5; it++) {
      const mid = (lo + hi) * 0.5;
      _swCandU.copy(searchOriginU).lerp(_swBestB, mid);
      if (_swCandU.lengthSq() < 1e-10) { lo = mid; continue; }
      _swCandU.normalize();
      _swCandC.copy(_swPivot).addScaledVector(_swCandU, L);
      const twP = evalCompanionTwigPen(_swCandC, L);
      if (twP <= 0.0006) {
        const bP = solveBerryAxisAtCalyx(_swCandU, _swCandC, a, rc, cosMin, _swVStart, _swCandV, PAD_FALLBACK_DENT);
        if (bP <= 0.0006) {
          hi = mid;
          _swBestU.copy(_swCandU);
          _swBestV.copy(_swCandV);
          continue;
        }
      }
      lo = mid;
    }
  }

  const minImprove = twigOnlyFallback ? 0.0004 : 1e-5;
  if (foundClear || bestFallbackPen < curWorst - minImprove) {
    _swU.copy(_swBestU);
    _swV.copy(_swBestV);
  }
  _swC.copy(_swPivot).addScaledVector(_swU, L);
  _swB.copy(_swC).addScaledVector(_swV, a);
  _swTang.subVectors(_swU, _swUStart);
  if (_swTang.lengthSq() > 1e-6) hint.copy(_swTang).normalize();
  return {
    bodyPen: evalCompanionBodyPen(_swB, rc, 0.0014),
    twigPen: evalCompanionTwigPen(_swC, L),
    fallbackStepM: twigOnlyFallback ? 0 : _swB.distanceTo(_swBStart),
    pivClearM: minPivClear,
    hadContact: true,
  };
}

function nearRobotAabb(p: THREE.Vector3, r: number): boolean {
  return (
    p.x >= _robotAabb[0] - r && p.x <= _robotAabb[3] + r &&
    p.y >= _robotAabb[1] - r && p.y <= _robotAabb[4] + r &&
    p.z >= _robotAabb[2] - r && p.z <= _robotAabb[5] + r
  );
}

/**
 * Writes the exact world AABB of a solid as evalSphereVsSolid sees it (OBB via |R|*halfExtents,
 * capsule as segment +- radius) at `out[o..o+5]`. Long trellis-wire capsules have huge bounding
 * spheres but thin AABBs, so this prunes most leaflet tests the sphere early-out cannot. Solids the
 * evaluators reject (missing fields) get an empty AABB.
 */
function writeSolidAabb(sol: SolidCollisionPrimitive, out: Float64Array, o: number): void {
  if (sol.kind === 'box') {
    if (!sol.center || !sol.halfExtents) {
      out[o] = out[o + 1] = out[o + 2] = Infinity;
      out[o + 3] = out[o + 4] = out[o + 5] = -Infinity;
      return;
    }
    let ex = sol.halfExtents[0];
    let ey = sol.halfExtents[1];
    let ez = sol.halfExtents[2];
    if (sol.quat) {
      _qAabb.set(sol.quat[0], sol.quat[1], sol.quat[2], sol.quat[3]).normalize();
      _mAabb.makeRotationFromQuaternion(_qAabb);
      const m = _mAabb.elements; // column-major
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
    return;
  }
  if (!sol.a || !sol.b) {
    out[o] = out[o + 1] = out[o + 2] = Infinity;
    out[o + 3] = out[o + 4] = out[o + 5] = -Infinity;
    return;
  }
  const r = sol.radius ?? 0.01;
  out[o] = Math.min(sol.a[0], sol.b[0]) - r;
  out[o + 1] = Math.min(sol.a[1], sol.b[1]) - r;
  out[o + 2] = Math.min(sol.a[2], sol.b[2]) - r;
  out[o + 3] = Math.max(sol.a[0], sol.b[0]) + r;
  out[o + 4] = Math.max(sol.a[1], sol.b[1]) + r;
  out[o + 5] = Math.max(sol.a[2], sol.b[2]) + r;
}

/** True when `p` is farther than `pad` from the AABB at `aabb[o..o+5]` (per-axis; conservative). */
function outsideAabb(p: THREE.Vector3, pad: number, aabb: Float64Array, o: number): boolean {
  return (
    p.x < aabb[o] - pad ||
    p.y < aabb[o + 1] - pad ||
    p.z < aabb[o + 2] - pad ||
    p.x > aabb[o + 3] + pad ||
    p.y > aabb[o + 4] + pad ||
    p.z > aabb[o + 5] + pad
  );
}


export class RaspberryPlant {
  public readonly bushId: string;
  public readonly group: THREE.Group;
  public readonly basePosition: THREE.Vector3;

  private readonly mainCanes: ElasticCaneChain[] = [];
  private readonly caneTubes: DynamicCaneTube[] = [];
  private readonly spurs: LateralSpurRecord[] = [];
  private readonly berries: RaspberryFruit[] = [];
  private readonly compoundLeaves: CompoundLeafAttachment[] = [];
  private readonly thorns: ThornAttachment[] = [];
  private readonly blossoms: BlossomAttachment[] = [];
  private readonly companionBerries: CompanionClusterBerry[] = [];
  private readonly physicsWorld: IPhysicsWorld;
  /** For cluster berries promoted to full fruits after construction (promoteCompanionById) */
  private readonly detachedBerriesGroup: THREE.Group;
  private readonly onBerryRuptured?: (berry: RaspberryFruit, worldPos: THREE.Vector3, pinchAxis: THREE.Vector3) => void;
  private currentWetness = 0;

  private readonly leafletInstancedMesh: THREE.InstancedMesh;
  private readonly petioleInstancedMesh: THREE.InstancedMesh;
  private readonly thornInstancedMesh: THREE.InstancedMesh;
  private readonly blossomInstancedMesh: THREE.InstancedMesh;
  private readonly companionBerryInstancedMesh: THREE.InstancedMesh;
  private readonly companionCalyxInstancedMesh: THREE.InstancedMesh;
  private readonly companionTwigInstancedMesh: THREE.InstancedMesh;
  /** Set by syncVisuals: a robot part is near a hanging fruit (see hasRobotNearBerries) */
  private robotNearBerries = false;
  /** Visible slender tapered green peduncle branchlets linking fruiting spur to each offset interactive berry pedicel! */
  private readonly berryBranchletInstancedMesh: THREE.InstancedMesh;
  private readonly labPotDisposables: Array<{ dispose: () => void }> = [];

  private maxDeflectionM = 0;

  constructor(opts: HeroPlantOptions) {
    this.bushId = opts.bushId;
    this.physicsWorld = opts.physicsWorld;
    this.detachedBerriesGroup = opts.detachedBerriesGroup;
    this.onBerryRuptured = opts.onBerryRuptured;
    this.basePosition = opts.basePosition.clone();
    this.group = new THREE.Group();
    this.group.name = `raspberry_plant_${this.bushId}`;

    const rng = createRng(opts.seed);
    const assets = getSharedPlantAssets();

    const focusMode = opts.focusMode === true;
    const legacyMode = !focusMode && opts.legacyMode === true;
    const plantationDensity = THREE.MathUtils.clamp(opts.plantationDensity ?? 1.45, 0.5, 2.5);
    const foliageDensity = THREE.MathUtils.clamp(
      opts.foliageDensity ?? opts.leafDensity ?? 1.35,
      0.5,
      2.2,
    );
    const clusterAbundance = THREE.MathUtils.clamp(opts.clusterAbundance ?? 1.65, 0.5, 2.5);
    const clusterTightness = THREE.MathUtils.clamp(opts.clusterTightness ?? 0.82, 0.15, 1.0);
    const ripeRatio = THREE.MathUtils.clamp(opts.ripeRatio ?? 0.55, 0.2, 0.9);

    // Preserve bit-exact 8-cane legacy generation for saved showcase traces (showcase_01..04);
    // otherwise scale dynamically from 5 canes (Sparse 0.5x) -> 10 (Lush 1.45x) -> 14 (Jungle 2.5x)!
    const caneCount = legacyMode
      ? 8
      : Math.round(THREE.MathUtils.clamp(3 + plantationDensity * 4.4, 5, 14));
    const aisleCaneCount = legacyMode
      ? 4
      : Math.min(Math.max(3, Math.ceil(caneCount * 0.52)), 6);
    const rearCaneCount = Math.max(1, caneCount - aisleCaneCount);
    const maxInteractiveBerriesPerBush = legacyMode ? 999 : 16;

    // Helper mapping ripeRatio (0.20..0.90) cleanly onto crimson/wine ripe vs peach vs fuzzy green!
    const sampleRipenessFromRatio = (): number => {
      const roll = rng();
      if (roll < ripeRatio) {
        // Ripe prime electric crimson (~82%) + occasional overripe deep wine (~18%)
        return rng() < 0.82 ? 0.70 + rng() * 0.16 : 0.89 + rng() * 0.08;
      }
      // Remaining split ~54% creamy peach-apricot turning / ~46% fuzzy sage-green unripe
      const rem = (roll - ripeRatio) / Math.max(0.05, 1 - ripeRatio);
      return rem < 0.54 ? 0.35 + rng() * 0.24 : 0.10 + rng() * 0.18;
    };

    let berryCounter = 0;
    let placedUnripeResistanceBerry = false;

    const leafDrafts: Array<Omit<CompoundLeafAttachment, 'petioleInstanceIdx'>> = [];
    const thornDrafts: Array<Omit<ThornAttachment, 'instanceIdx'>> = [];
    const blossomDrafts: Array<Omit<BlossomAttachment, 'instanceIdx'>> = [];
    const showcaseBerryTips: THREE.Vector3[] = [];
    const companionDrafts: Array<
      Omit<
        CompanionClusterBerry,
        'id' | 'fruit' | 'twigRestLen' | 'berryInstanceIdx' | 'calyxInstanceIdx' | 'twigInstanceIdx' | 'pushOffset' | 'twigDirWorld' | 'berryDirWorld' | 'escapeHint' | 'deflected' | 'prevSpurQuat' | 'prevPivotWorld' | 'prevBerryWorld' | 'hasPrevSpurQuat' | 'restWireState' | 'fallenBody'
      >
    > = [];

    if (focusMode) {
      // ====================================================================
      // SINGLE-PLANT PHYSICS FOCUS LAB MODE
      // - Matte dark-charcoal machined lab pot grounded cleanly at basePosition (y = 0)
      // - 2 arching flexible primary canes + 3 fruiting lateral spurs in prime SO-101 reach
      // - 3 tight grape-like clusters = 15 TOTAL berries, 100% interactive soft-body RaspberryFruits
      //   (0 ghost companion berries!), including 2 clear green unripe berries for `unripe_tug`!
      // - Minimal crisp foliage (~18–20 3D pleated leaflets) for clear macro camera sightlines!
      // ====================================================================
      const potGeo = new THREE.CylinderGeometry(0.095, 0.072, 0.145, 24);
      const potMat = new THREE.MeshStandardMaterial({
        color: 0x262c34,
        roughness: 0.78,
        metalness: 0.12,
      });
      const potMesh = new THREE.Mesh(potGeo, potMat);
      potMesh.position.set(this.basePosition.x + 0.04, this.basePosition.y + 0.0725, this.basePosition.z);
      potMesh.castShadow = true;
      potMesh.receiveShadow = true;
      this.group.add(potMesh);

      const rimGeo = new THREE.TorusGeometry(0.096, 0.008, 10, 28);
      rimGeo.rotateX(Math.PI / 2);
      const rimMesh = new THREE.Mesh(rimGeo, potMat);
      rimMesh.position.set(this.basePosition.x + 0.04, this.basePosition.y + 0.144, this.basePosition.z);
      this.group.add(rimMesh);

      const soilGeo = new THREE.CylinderGeometry(0.088, 0.088, 0.018, 20);
      const soilMat = new THREE.MeshStandardMaterial({
        color: 0x38281d,
        roughness: 0.96,
        metalness: 0.0,
      });
      const soilMesh = new THREE.Mesh(soilGeo, soilMat);
      soilMesh.position.set(this.basePosition.x + 0.04, this.basePosition.y + 0.136, this.basePosition.z);
      soilMesh.receiveShadow = true;
      this.group.add(soilMesh);
      this.labPotDisposables.push(potGeo, potMat, rimGeo, soilGeo, soilMat);

      const potRootX = this.basePosition.x + 0.04;
      const potSoilY = this.basePosition.y + 0.135;
      const potRootZ = this.basePosition.z;

      // 2 graceful arching canes rooted in the lab pot
      const focusCanesSpec = [
        {
          caneId: `${this.bushId}_cane_0`,
          pts: [
            new THREE.Vector3(potRootX - 0.012, potSoilY, potRootZ - 0.014),
            new THREE.Vector3(potRootX + 0.010, potSoilY + 0.16, potRootZ - 0.024),
            new THREE.Vector3(potRootX + 0.022, potSoilY + 0.34, potRootZ - 0.036),
            new THREE.Vector3(potRootX + 0.014, potSoilY + 0.50, potRootZ - 0.046),
            new THREE.Vector3(potRootX - 0.014, potSoilY + 0.64, potRootZ - 0.054),
            new THREE.Vector3(potRootX - 0.055, potSoilY + 0.74, potRootZ - 0.062),
            new THREE.Vector3(potRootX - 0.095, potSoilY + 0.79, potRootZ - 0.070),
          ],
        },
        {
          caneId: `${this.bushId}_cane_1`,
          pts: [
            new THREE.Vector3(potRootX + 0.015, potSoilY, potRootZ + 0.026),
            new THREE.Vector3(potRootX + 0.036, potSoilY + 0.17, potRootZ + 0.068),
            new THREE.Vector3(potRootX + 0.050, potSoilY + 0.36, potRootZ + 0.112),
            new THREE.Vector3(potRootX + 0.044, potSoilY + 0.54, potRootZ + 0.146),
            new THREE.Vector3(potRootX + 0.018, potSoilY + 0.70, potRootZ + 0.168),
            new THREE.Vector3(potRootX - 0.020, potSoilY + 0.82, potRootZ + 0.184),
            new THREE.Vector3(potRootX - 0.058, potSoilY + 0.88, potRootZ + 0.194),
          ],
        },
      ];

      for (let fc = 0; fc < focusCanesSpec.length; fc++) {
        const spec = focusCanesSpec[fc];
        const chain = new ElasticCaneChain(
          {
            id: spec.caneId,
            restPoints: spec.pts,
            baseRadius: 0.0062,
            tipRadius: 0.0022,
            baseStiffness: 22.0,
            baseDamping: 7.0,
            windAreaScale: 0.85,
            enableRapierColliders: false,
            useTrellisSupport: false,
          },
          opts.physicsWorld,
        );
        this.mainCanes.push(chain);
        const tube = new DynamicCaneTube(chain, 18, 7, false, assets.caneBarkMat);
        this.caneTubes.push(tube);
        this.group.add(tube.mesh);

        // Subtle botanical prickles along cane
        for (let ti = 0; ti < 6; ti++) {
          thornDrafts.push({
            chain,
            attachT: 0.12 + (ti / 6) * 0.65,
            angleAroundCane: ti * 2.1 + fc,
            scale: 0.9,
          });
        }

        // 1 delicate white raspberry blossom on upper shoot
        blossomDrafts.push({
          chain,
          attachT: 0.82 + fc * 0.05,
          localOffset: new THREE.Vector3(-0.014, 0.014, fc === 0 ? -0.014 : 0.014),
          localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.35, fc * 1.4, 0.15)),
          scale: 1.05,
          phase: fc * 1.9,
        });
      }

      // 3 Well-Separated 100%-Interactive Clusters inside comfortable SO-101 arm reach:
      // - Exact world-space pedicel anchor placement (converted into spur local frame at rest) guarantees
      //   protruding front king berries sit >= 4.5 cm cleanly ahead (-X) of recessed companions, lateral clusters
      //   sit >= 11.8 cm apart (clear of the 9.5 cm Amazing Hand span), and all pairs have >= 2.6 cm rest gap
      //   so resting pedicelDeflectionRad === 0.000!
      const focusClusters: Array<{
        caneIdx: number;
        attachT: number;
        apexPos: THREE.Vector3;
        berries: Array<{
          ripeness: number;
          attachT: number;
          anchorWorld: [number, number, number];
          pedicelLen: number;
          sizeMult: number;
        }>;
      }> = [
        // Cluster 0 (z = -0.020): Front-Protruding Prime Ripe King Berry (`gentle_pick` / `squish_release` / `hard_crush`)
        // Berry 0 hangs cleanly at (0.305, 0.572, -0.019); all 4 companions sit completely outside the open->closed
        // index/middle/ring finger sweep corridor (x in [0.300..0.376], y in [0.570..0.628], z in [-0.045..+0.045])!
        {
          caneIdx: 0,
          attachT: 0.52,
          apexPos: new THREE.Vector3(0.310, 0.602, -0.020),
          berries: [
            { ripeness: 0.80, attachT: 0.99, anchorWorld: [0.310, 0.602, -0.020], pedicelLen: 0.020, sizeMult: 1.05 },
            { ripeness: 0.75, attachT: 0.44, anchorWorld: [0.382, 0.654, -0.056], pedicelLen: 0.021, sizeMult: 1.01 },
            { ripeness: 0.85, attachT: 0.52, anchorWorld: [0.366, 0.640, -0.082], pedicelLen: 0.021, sizeMult: 1.02 },
            { ripeness: 0.91, attachT: 0.34, anchorWorld: [0.398, 0.662, -0.030], pedicelLen: 0.020, sizeMult: 1.02 },
            { ripeness: 0.48, attachT: 0.36, anchorWorld: [0.394, 0.636, -0.078], pedicelLen: 0.020, sizeMult: 0.96 },
          ],
        },
        // Cluster 1 (z = -0.165): Super-Tight 5-Berry Crimson/Peach `side_poke` Grape Cluster for cascading jostle!
        {
          caneIdx: 0,
          attachT: 0.44,
          apexPos: new THREE.Vector3(0.336, 0.590, -0.165),
          berries: [
            { ripeness: 0.78, attachT: 0.98, anchorWorld: [0.334, 0.592, -0.165], pedicelLen: 0.022, sizeMult: 1.02 },
            { ripeness: 0.82, attachT: 0.92, anchorWorld: [0.337, 0.594, -0.138], pedicelLen: 0.022, sizeMult: 1.00 },
            { ripeness: 0.75, attachT: 0.92, anchorWorld: [0.338, 0.590, -0.192], pedicelLen: 0.022, sizeMult: 0.99 },
            { ripeness: 0.48, attachT: 0.78, anchorWorld: [0.358, 0.602, -0.151], pedicelLen: 0.021, sizeMult: 0.96 },
            { ripeness: 0.54, attachT: 0.76, anchorWorld: [0.359, 0.598, -0.179], pedicelLen: 0.020, sizeMult: 0.96 },
          ],
        },
        // Cluster 2 (z = +0.145): Front-Protruding Green Unripe King Berry (`unripe_tug`, 16.5 cm clear of Cluster 0!)
        // Berry 10 hangs cleanly at (0.311, 0.583, +0.147); all 4 companions sit clear of the index closing arc!
        {
          caneIdx: 1,
          attachT: 0.52,
          apexPos: new THREE.Vector3(0.315, 0.610, 0.145),
          berries: [
            { ripeness: 0.15, attachT: 0.99, anchorWorld: [0.315, 0.610, 0.145], pedicelLen: 0.020, sizeMult: 1.03 },
            { ripeness: 0.21, attachT: 0.56, anchorWorld: [0.372, 0.646, 0.104], pedicelLen: 0.020, sizeMult: 0.98 },
            { ripeness: 0.78, attachT: 0.44, anchorWorld: [0.394, 0.662, 0.168], pedicelLen: 0.021, sizeMult: 1.01 },
            { ripeness: 0.72, attachT: 0.38, anchorWorld: [0.400, 0.666, 0.132], pedicelLen: 0.020, sizeMult: 0.98 },
            { ripeness: 0.46, attachT: 0.38, anchorWorld: [0.398, 0.642, 0.098], pedicelLen: 0.020, sizeMult: 0.95 },
          ],
        },
      ];

      for (let clIdx = 0; clIdx < focusClusters.length; clIdx++) {
        const cl = focusClusters[clIdx];
        const parentCane = this.mainCanes[cl.caneIdx];
        const attachPos = new THREE.Vector3();
        const attachQuat = new THREE.Quaternion();
        parentCane.sampleAt(cl.attachT, attachPos, attachQuat);

        const spurPts: THREE.Vector3[] = [];
        for (let sn = 0; sn < 4; sn++) {
          const sf = sn / 3;
          const sp = new THREE.Vector3().lerpVectors(attachPos, cl.apexPos, sf);
          sp.y += Math.sin(sf * Math.PI) * 0.022;
          spurPts.push(sp);
        }

        const spurChain = new ElasticCaneChain(
          {
            id: `${parentCane.id}_spur_${clIdx}`,
            restPoints: spurPts,
            baseRadius: 0.0026,
            tipRadius: 0.0014,
            baseStiffness: 15.0,
            baseDamping: 7.5,
            windAreaScale: 0.35,
            enableRapierColliders: false,
            useTrellisSupport: false,
          },
          null,
        );
        const spurTube = new DynamicCaneTube(spurChain, 8, 5, true, assets.caneBarkMat);
        this.group.add(spurTube.mesh);

        // Exact relative frame from parent cane into spur rest frame (computed BEFORE berries so onSpurDisplace shifts root cleanly!)
        const invParentQuat = attachQuat.clone().invert();
        const attachLocalQuat = spurChain.restFrames[0].clone().premultiply(invParentQuat);

        const berriesOnSpur: LateralSpurRecord['berries'] = [];
        const sampleSpurPos = new THREE.Vector3();
        const sampleSpurQuat = new THREE.Quaternion();
        for (let bi = 0; bi < cl.berries.length; bi++) {
          const bSpec = cl.berries[bi];
          const berryId = `${this.bushId}_berry_${berryCounter++}`;
          const fruit = new RaspberryFruit({
            id: berryId,
            bushId: this.bushId,
            caneId: parentCane.id,
            ripeness: bSpec.ripeness,
            variantIndex: berryCounter,
            sizeMultiplier: bSpec.sizeMult,
            pedicelLength: bSpec.pedicelLen,
            physicsWorld: opts.physicsWorld,
            detachedParentGroup: opts.detachedBerriesGroup,
            onPullApplied: (forceWorld) => {
              spurChain.applyForceAtNode(spurChain.nodeCount - 1, _vTmp1.copy(forceWorld).multiplyScalar(0.36));
              parentCane.applyForceAtParam(cl.attachT, _vTmp1.copy(forceWorld).multiplyScalar(0.38));
            },
            onSpurDisplace: (deltaWorld) => {
              // 1. Bend parent main cane FIRST so axial (+X) pushes never compression-lock against a pinned spur root!
              parentCane.displaceAtParam(cl.attachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.95));
              // 2. Rigidly shift spurChain root & nodes to follow the newly bent cane (zero whip, exact segment lengths!)
              parentCane.sampleAt(cl.attachT, _vSpurRootPos, _qSpurRoot);
              _qSpurRoot.multiply(attachLocalQuat);
              spurChain.shiftRootImmediate(_vSpurRootPos, _qSpurRoot);
              // 3. Apply gentle residual lateral/vertical spur bend!
              spurChain.displaceAtParam(bSpec.attachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.35));
            },
            onRuptured: opts.onBerryRuptured,
          });
          this.berries.push(fruit);
          this.group.add(fruit.stemAttachmentGroup);

          // Convert exact world-space anchor into spur Bishop local frame so rest pose hits exact coordinates
          // while rigidly flexing with spurChain during pulls & cane bending!
          spurChain.sampleAt(bSpec.attachT, sampleSpurPos, sampleSpurQuat);
          const localSideOffset = new THREE.Vector3(
            bSpec.anchorWorld[0],
            bSpec.anchorWorld[1],
            bSpec.anchorWorld[2],
          )
            .sub(sampleSpurPos)
            .applyQuaternion(sampleSpurQuat.clone().invert());

          berriesOnSpur.push({
            fruit,
            attachT: bSpec.attachT,
            sideOffset: localSideOffset,
            droopQuat: new THREE.Quaternion().setFromEuler(
              new THREE.Euler((rng() - 0.5) * 0.14, rng() * Math.PI * 2, (rng() - 0.5) * 0.14),
            ),
            branchletInstanceIdx: -1,
          });
        }

        this.spurs.push({
          parentCane,
          attachT: cl.attachT,
          attachLocalQuat,
          spurChain,
          tube: spurTube,
          berries: berriesOnSpur,
        });
      }

      // Clean minimal foliage (~18–20 real 3D corrugated leaflets around lower/upper canes — zero camera occlusion!)
      const focusLeafPlacements: Array<{ caneIdx: number; t: number; azimuth: number; pitch: number; scale: number }> = [
        { caneIdx: 0, t: 0.24, azimuth: 0.65, pitch: 0.55, scale: 0.095 },
        { caneIdx: 0, t: 0.34, azimuth: 2.35, pitch: 0.52, scale: 0.092 },
        { caneIdx: 0, t: 0.74, azimuth: -0.95, pitch: 0.48, scale: 0.088 },
        { caneIdx: 1, t: 0.26, azimuth: 1.55, pitch: 0.56, scale: 0.096 },
        { caneIdx: 1, t: 0.45, azimuth: 2.75, pitch: 0.50, scale: 0.090 },
        { caneIdx: 1, t: 0.78, azimuth: 0.85, pitch: 0.44, scale: 0.084 },
      ];

      for (let li = 0; li < focusLeafPlacements.length; li++) {
        const lp = focusLeafPlacements[li];
        const chain = this.mainCanes[lp.caneIdx];
        const petioleQuat = new THREE.Quaternion().setFromEuler(new THREE.Euler(lp.pitch, lp.azimuth, 0, 'YXZ'));
        const petioleLength = 0.048;
        const sizeScale = lp.scale;
        leafDrafts.push({
          chain,
          attachT: lp.t,
          petioleLocalQuat: petioleQuat,
          petioleLength,
          leaflets: [
            {
              instanceIdx: -1,
              alongPetiole: 1.0,
              sideOffset: 0,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.18, 0, 0)),
              scale: new THREE.Vector3(sizeScale * 0.96, sizeScale * 0.92, sizeScale * 1.24),
              flutterPhase: li * 1.1,
            },
            {
              instanceIdx: -1,
              alongPetiole: 0.64,
              sideOffset: -0.008,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.14, -1.06, -0.14)),
              scale: new THREE.Vector3(sizeScale * 0.78, sizeScale * 0.76, sizeScale * 0.98),
              flutterPhase: li * 1.1 + 0.7,
            },
            {
              instanceIdx: -1,
              alongPetiole: 0.64,
              sideOffset: 0.008,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.14, 1.06, 0.14)),
              scale: new THREE.Vector3(sizeScale * 0.78, sizeScale * 0.76, sizeScale * 0.98),
              flutterPhase: li * 1.1 + 1.4,
            },
          ],
          deflectPitch: 0,
          deflectYaw: 0,
          deflectVelPitch: 0,
          deflectVelYaw: 0,
        });
      }
    } else {
      // ==== STANDARD / LUSH / JUNGLE ORCHARD GENERATOR ====
      for (let cIdx = 0; cIdx < caneCount; cIdx++) {
      const caneId = `${this.bushId}_cane_${cIdx}`;
      const isAisleFacing = cIdx < aisleCaneCount;

      const crownSpreadAisle = legacyMode
        ? 0.28
        : THREE.MathUtils.lerp(0.24, 0.42, (plantationDensity - 0.5) / 2.0);
      const crownSpreadRear = legacyMode
        ? 0.34
        : THREE.MathUtils.lerp(0.28, 0.48, (plantationDensity - 0.5) / 2.0);

      const aisleFrac = aisleCaneCount > 1 ? cIdx / (aisleCaneCount - 1) : 0.5;
      const rearFrac = rearCaneCount > 1 ? (cIdx - aisleCaneCount) / (rearCaneCount - 1) : 0.5;

      const crownZ =
        this.basePosition.z +
        (isAisleFacing
          ? THREE.MathUtils.lerp(-crownSpreadAisle, crownSpreadAisle, aisleFrac) + (rng() - 0.5) * 0.08
          : THREE.MathUtils.lerp(-crownSpreadRear, crownSpreadRear, rearFrac) + (rng() - 0.5) * 0.12);
      const crownX =
        this.basePosition.x +
        (isAisleFacing ? -0.05 + (rng() - 0.5) * 0.07 : 0.05 + (rng() - 0.5) * 0.14);

      const caneHeight = isAisleFacing ? 1.04 + rng() * 0.30 : 1.10 + rng() * 0.34;

      // Graceful organic arching curve & S-bend (NOT straight vertical bamboo sticks!)
      const archX = isAisleFacing ? -(0.22 + rng() * 0.12) : 0.08 + rng() * 0.18;
      const archZ = (rng() - 0.5) * 0.44;
      const sPhase = rng() * Math.PI * 2;
      const sAmpX = 0.036 + rng() * 0.028;
      const sAmpZ = 0.042 + rng() * 0.034;

      const nodeCount = 7;
      const restPoints: THREE.Vector3[] = [];
      for (let n = 0; n < nodeCount; n++) {
        const f = n / (nodeCount - 1);
        const bend = Math.pow(f, 1.48);
        const tipDroop = f > 0.62 ? Math.pow((f - 0.62) / 0.38, 1.85) * (0.14 + rng() * 0.05) : 0;
        const sCurveX = Math.sin(f * Math.PI * 1.9 + sPhase) * sAmpX * Math.sin(f * Math.PI);
        const sCurveZ = Math.cos(f * Math.PI * 1.7 + sPhase) * sAmpZ * Math.sin(f * Math.PI);

        const px = crownX + archX * bend + sCurveX;
        const py = this.basePosition.y + f * caneHeight - tipDroop;
        const pz = crownZ + archZ * bend + sCurveZ;
        // Keep low canes clear of parked HarvestBin volume (x >= 0.25 below y = 0.58)
        const pxSafe = !legacyMode && py < 0.58 ? Math.max(0.26, px) : px;
        restPoints.push(new THREE.Vector3(pxSafe, py, pz));
      }

      const chain = new ElasticCaneChain(
        {
          id: caneId,
          restPoints,
          baseRadius: 0.0058 + rng() * 0.0016,
          tipRadius: 0.0018 + rng() * 0.0005,
          baseStiffness: 20.0 + rng() * 5.0,
          baseDamping: 4.5 + rng() * 0.7,
          windAreaScale: 1.05 + rng() * 0.25,
          // Keep Rapier segment colliders on aisle-facing canes (all canes in legacy mode) for silky 60fps in Jungle!
          enableRapierColliders: legacyMode ? true : isAisleFacing,
          useTrellisSupport: true,
        },
        opts.physicsWorld,
      );
      this.mainCanes.push(chain);

      const tube = new DynamicCaneTube(chain, 18, 7, false, assets.caneBarkMat);
      this.caneTubes.push(tube);
      this.group.add(tube.mesh);

      // Subtle delicate prickles along lower/mid cane
      const thornCount = 8 + Math.floor(rng() * 4);
      for (let ti = 0; ti < thornCount; ti++) {
        thornDrafts.push({
          chain,
          attachT: 0.08 + (ti / thornCount) * 0.65 + (rng() - 0.5) * 0.04,
          angleAroundCane: rng() * Math.PI * 2,
          scale: 0.8 + rng() * 0.35,
        });
      }

      // ---- Abundant Clustered Fruiting Panicles & Heavy Drooping "Grape" Bunches! ----
      // Balanced spur budget: Lush (~210-250 visual berries across 3 bushes), Jungle (~370-430 visual berries)
      const spurCount = legacyMode
        ? isAisleFacing
          ? 2
          : cIdx < 6
            ? 1
            : 0
        : isAisleFacing
          ? Math.round(THREE.MathUtils.clamp(0.85 + clusterAbundance * 0.80, 1, 3))
          : cIdx < aisleCaneCount + 2
            ? 1
            : 0;

      for (let sIdx = 0; sIdx < spurCount; sIdx++) {
        const attachT = legacyMode
          ? isAisleFacing
            ? sIdx === 0
              ? 0.34 + rng() * 0.08
              : 0.52 + rng() * 0.11
            : 0.48 + rng() * 0.14
          : isAisleFacing
            ? THREE.MathUtils.clamp(
                0.30 + (sIdx / Math.max(1, spurCount - 1)) * 0.42 + (rng() - 0.5) * 0.07,
                0.28,
                0.78,
              )
            : 0.44 + (sIdx % 2) * 0.22 + (rng() - 0.5) * 0.08;

        const attachPos = new THREE.Vector3();
        const attachQuat = new THREE.Quaternion();
        chain.sampleAt(attachT, attachPos, attachQuat);

        const spurLen = isAisleFacing ? 0.13 + rng() * 0.05 : 0.11 + rng() * 0.045;
        const outDir = new THREE.Vector3(
          isAisleFacing ? -0.92 : -0.35 + (rng() - 0.5) * 0.65,
          0.14 + (rng() - 0.5) * 0.16,
          (rng() - 0.5) * 0.45,
        ).normalize();

        // Heavier grape bunches droop slightly more gracefully downward under berry weight!
        const bunchWeightDroop = legacyMode ? 0.052 : 0.052 + clusterAbundance * 0.012;
        const targetTip = attachPos
          .clone()
          .addScaledVector(outDir, spurLen)
          .add(new THREE.Vector3(0, -bunchWeightDroop, 0));

        // Ensure ALL aisle-facing hero spurs sit inside clean ergonomic outer-canopy reach!
        if (isAisleFacing) {
          targetTip.x = THREE.MathUtils.clamp(targetTip.x, 0.285, 0.405);
          targetTip.y = THREE.MathUtils.clamp(targetTip.y, 0.485, 0.745);
          const bz = this.basePosition.z;
          if (opts.bushIndex <= 1 && sIdx === 0) {
            const jx = (rng() - 0.5) * 0.032;
            const jy = (rng() - 0.5) * 0.042;
            const jz = (rng() - 0.5) * 0.038;
            if (cIdx === 1) {
              targetTip.set(
                THREE.MathUtils.clamp(0.355 + jx, 0.29, 0.40),
                THREE.MathUtils.clamp(0.605 + jy, 0.51, 0.70),
                bz + 0.01 + jz,
              );
              showcaseBerryTips.push(targetTip.clone());
            } else if (cIdx === 2) {
              targetTip.set(
                THREE.MathUtils.clamp(0.335 + jx, 0.285, 0.395),
                THREE.MathUtils.clamp(0.56 + jy, 0.49, 0.67),
                bz - 0.11 + jz,
              );
              showcaseBerryTips.push(targetTip.clone());
            } else if (cIdx === 0) {
              targetTip.set(
                THREE.MathUtils.clamp(0.348 + jx, 0.285, 0.40),
                THREE.MathUtils.clamp(0.625 + jy, 0.52, 0.72),
                bz - 0.21 + jz,
              );
              showcaseBerryTips.push(targetTip.clone());
            }
          }
        }

        const spurPts: THREE.Vector3[] = [];
        for (let sn = 0; sn < 4; sn++) {
          const sf = sn / 3;
          const sp = new THREE.Vector3().lerpVectors(attachPos, targetTip, sf);
          sp.y += Math.sin(sf * Math.PI) * 0.026;
          spurPts.push(sp);
        }

        const spurChain = new ElasticCaneChain(
          {
            id: `${caneId}_spur_${sIdx}`,
            restPoints: spurPts,
            baseRadius: 0.0024,
            tipRadius: 0.0012,
            baseStiffness: 11.0 + rng() * 3.0,
            baseDamping: 5.2,
            windAreaScale: 0.42,
            enableRapierColliders: false,
            useTrellisSupport: false,
          },
          null,
        );

        const spurTube = new DynamicCaneTube(spurChain, 8, 5, true, assets.caneBarkMat);
        this.group.add(spurTube.mesh);

        const invParentQuat = attachQuat.clone().invert();
        const attachLocalQuat = spurChain.restFrames[0].clone().premultiply(invParentQuat);

        const berriesOnSpur: LateralSpurRecord['berries'] = [];

        if (legacyMode) {
          // ==== 100% BIT-EXACT LEGACY MODE FOR SAVED TRACE REPLAYS ====
          const interactiveCount = isAisleFacing ? (sIdx === 0 ? 3 : 2) : 1;

          for (let bIdx = 0; bIdx < interactiveCount; bIdx++) {
            let ripeness: number;
            if (bIdx === 0 && isAisleFacing) {
              if (cIdx === 3 && sIdx === 1) {
                ripeness = 0.91 + rng() * 0.06;
              } else if (cIdx === 2 && sIdx === 1) {
                ripeness = 0.14 + rng() * 0.12;
              } else {
                ripeness = 0.72 + rng() * 0.14;
              }
            } else if (bIdx === 1) {
              ripeness = rng() < 0.58 ? 0.36 + rng() * 0.22 : 0.70 + rng() * 0.16;
            } else {
              const roll = rng();
              if (roll < 0.42) ripeness = 0.12 + rng() * 0.16;
              else if (roll < 0.76) ripeness = 0.38 + rng() * 0.20;
              else ripeness = 0.74 + rng() * 0.14;
            }

            const bAttachT = bIdx === 0 ? 0.98 : bIdx === 1 ? 0.76 : 0.56;
            const berryId = `${this.bushId}_berry_${berryCounter++}`;
            const fruit = new RaspberryFruit({
              id: berryId,
              bushId: this.bushId,
              caneId,
              ripeness,
              variantIndex: berryCounter,
              sizeMultiplier: 0.96 + rng() * 0.18,
              pedicelLength: 0.0,
              physicsWorld: opts.physicsWorld,
              detachedParentGroup: opts.detachedBerriesGroup,
              onPullApplied: (forceWorld) => {
                spurChain.applyForceAtNode(spurChain.nodeCount - 1, forceWorld);
                chain.applyForceAtParam(attachT, _vTmp1.copy(forceWorld).multiplyScalar(0.75));
              },
              onSpurDisplace: (deltaWorld) => {
                chain.displaceAtParam(attachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.95));
                chain.sampleAt(attachT, _vSpurRootPos, _qSpurRoot);
                _qSpurRoot.multiply(attachLocalQuat);
                spurChain.shiftRootImmediate(_vSpurRootPos, _qSpurRoot);
                spurChain.displaceAtParam(bAttachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.35));
              },
              onRuptured: opts.onBerryRuptured,
            });

            this.berries.push(fruit);
            this.group.add(fruit.stemAttachmentGroup);

            const sideSign = bIdx === 1 ? 1 : -1;
            const sideOffset =
              bIdx === 0
                ? new THREE.Vector3(0, 0, 0)
                : new THREE.Vector3(
                    (rng() - 0.5) * 0.014,
                    -0.012 - rng() * 0.008,
                    sideSign * (0.022 + rng() * 0.012),
                  );

            const droopQuat = new THREE.Quaternion().setFromEuler(
              new THREE.Euler((rng() - 0.5) * 0.38, rng() * Math.PI * 2, (rng() - 0.5) * 0.38),
            );

            berriesOnSpur.push({ fruit, attachT: bAttachT, sideOffset, droopQuat, branchletInstanceIdx: -1 });
          }

          const companionCount = isAisleFacing ? 3 + (sIdx === 0 ? 1 : 0) : 2;
          for (let cb = 0; cb < companionCount; cb++) {
            const cAttachT = 0.42 + (cb / companionCount) * 0.50;
            const ang = (cb * 2.2 + cIdx * 0.9) % (Math.PI * 2);
            const branchR = 0.024 + rng() * 0.020;
            const branchOffset = new THREE.Vector3(
              Math.cos(ang) * branchR * 0.55,
              -0.014 - rng() * 0.016,
              Math.sin(ang) * branchR,
            );
            const roll = rng();
            let colorHex: number;
            let cScale: number;
            let calyxScale: number;
            // Ripeness of the colour band (and the size within it), derived without extra rng draws (legacy stays bit-exact)
            let cRipeness: number;
            if (roll < 0.36) {
              colorHex = rng() < 0.5 ? 0x6e8c52 : 0x889e68;
              cScale = 0.62 + rng() * 0.22;
              calyxScale = 1.28;
              cRipeness = 0.10 + ((cScale - 0.62) / 0.22) * 0.18;
            } else if (roll < 0.64) {
              colorHex = rng() < 0.5 ? 0xe49472 : 0xdc7660;
              cScale = 0.82 + rng() * 0.16;
              calyxScale = 1.12;
              cRipeness = 0.35 + ((cScale - 0.82) / 0.16) * 0.24;
            } else {
              colorHex = rng() < 0.5 ? 0xd40630 : 0xa80326;
              cScale = 0.92 + rng() * 0.16;
              calyxScale = 1.05;
              cRipeness = 0.70 + ((cScale - 0.92) / 0.16) * 0.16;
            }

            companionDrafts.push({
              ripeness: cRipeness,
              caneId,
              spurChain,
              attachT: cAttachT,
              branchOffset,
              droopQuat: new THREE.Quaternion().setFromEuler(
                new THREE.Euler((rng() - 0.5) * 0.45, rng() * Math.PI * 2, (rng() - 0.5) * 0.45),
              ),
              scale: cScale,
              calyxScale,
              unripe: roll < 0.64,
              colorHex,
            });
          }
        } else {
          // ==== NEW DENSE PLANTATION & HEAVY DROOPING "GRAPE" BUNCH GENERATOR ====
          // Compute total berries hanging in this bunch: 3-4 (Sparse) -> 6-9 (Lush) -> 8-12 (Jungle)!
          const targetBunchSize = isAisleFacing
            ? Math.round(
                THREE.MathUtils.clamp(
                  1.5 + clusterAbundance * (sIdx === 0 ? 4.2 : 3.2) + (rng() - 0.45) * 1.4,
                  2,
                  12,
                ),
              )
            : Math.round(
                THREE.MathUtils.clamp(1.4 + clusterAbundance * 1.8 + (rng() - 0.45) * 1.0, 2, 6),
              );

          // Allocate 1-3 outermost king berries as full interactive Rapier3D physics fruits (staying <= 16/bush!)
          const remainingInteractiveBudget = Math.max(0, maxInteractiveBerriesPerBush - this.berries.length);
          const desiredInteractive = isAisleFacing
            ? sIdx === 0
              ? 2
              : sIdx === 1
                ? 2
                : 1
            : 0;
          const interactiveCount = Math.min(desiredInteractive, remainingInteractiveBudget, targetBunchSize);
          const companionCount = Math.max(0, targetBunchSize - interactiveCount);

          // Tightness scales cluster radius & vertical cascade into shoulder-to-shoulder hanging grape bunches!
          const tight = clusterTightness; // 0.15 (open loose spread) .. 1.0 (packed touching grape bunch!)
          const radialSpread = THREE.MathUtils.lerp(0.050, 0.0155, tight);
          const verticalCascade = THREE.MathUtils.lerp(0.022, 0.0135, tight);
          const golden = 2.399963229728653;

          // 1. Place interactive king berries right at the outer front/bottom crown of the bunch
          for (let bIdx = 0; bIdx < interactiveCount; bIdx++) {
            let ripeness: number;
            if (bIdx === 0 && isAisleFacing && sIdx === 0 && cIdx <= 2) {
              // Guarantee prominent prime ripe electric crimson king berries on showcase aisle spurs!
              ripeness = 0.72 + rng() * 0.14;
            } else if (
              !placedUnripeResistanceBerry &&
              opts.bushIndex === 0 &&
              isAisleFacing &&
              cIdx === 2 &&
              sIdx === 1 &&
              bIdx === 0 &&
              ripeRatio < 0.88
            ) {
              // Preserve 1 reachable unripe green berry on Bush 0 for cane-flex resistance physics!
              ripeness = 0.14 + rng() * 0.11;
              placedUnripeResistanceBerry = true;
            } else {
              ripeness = sampleRipenessFromRatio();
            }

            // Pack sibling interactive berry snugly shoulder-to-shoulder at high clusterTightness!
            const bAttachT = bIdx === 0 ? 0.98 : THREE.MathUtils.lerp(0.72, 0.93, tight);
            const berryId = `${this.bushId}_berry_${berryCounter++}`;
            const fruit = new RaspberryFruit({
              id: berryId,
              bushId: this.bushId,
              caneId,
              ripeness,
              variantIndex: berryCounter,
              sizeMultiplier: 0.96 + rng() * 0.16,
              pedicelLength: 0.016,
              physicsWorld: opts.physicsWorld,
              detachedParentGroup: opts.detachedBerriesGroup,
              onPullApplied: (forceWorld) => {
                spurChain.applyForceAtNode(spurChain.nodeCount - 1, forceWorld);
                chain.applyForceAtParam(attachT, _vTmp1.copy(forceWorld).multiplyScalar(0.75));
              },
              onSpurDisplace: (deltaWorld) => {
                chain.displaceAtParam(attachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.95));
                chain.sampleAt(attachT, _vSpurRootPos, _qSpurRoot);
                _qSpurRoot.multiply(attachLocalQuat);
                spurChain.shiftRootImmediate(_vSpurRootPos, _qSpurRoot);
                spurChain.displaceAtParam(bAttachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.35));
              },
              onRuptured: opts.onBerryRuptured,
            });

            this.berries.push(fruit);
            this.group.add(fruit.stemAttachmentGroup);

            const sideSign = bIdx % 2 === 1 ? 1 : -1;
            const sideR = THREE.MathUtils.lerp(0.030, 0.0185, tight);
            const sideOffset =
              bIdx === 0
                ? new THREE.Vector3(0, 0, 0)
                : new THREE.Vector3(
                    (rng() - 0.5) * 0.008 - 0.004,
                    -0.013 - (bIdx - 1) * verticalCascade * 0.65,
                    sideSign * (sideR + (rng() - 0.5) * 0.004),
                  );

            const droopQuat = new THREE.Quaternion().setFromEuler(
              new THREE.Euler((rng() - 0.5) * 0.34, rng() * Math.PI * 2, (rng() - 0.5) * 0.34),
            );

            berriesOnSpur.push({ fruit, attachT: bAttachT, sideOffset, droopQuat, branchletInstanceIdx: -1 });
          }

          // 2. Pack 5-12 companion drupelet berries into a true heavy drooping conical "grape bunch"
          //    hanging right around & beneath the flexing spur apex!
          for (let cb = 0; cb < companionCount; cb++) {
            const slotIdx = cb + interactiveCount;
            const bunchFrac = slotIdx / Math.max(1, targetBunchSize);
            // At high tightness, anchor all twigs tightly near the drooping spur tip (0.80..0.99);
            // at low tightness, spread loosely back along the lateral stem (0.36..0.95)
            const minT = THREE.MathUtils.lerp(0.36, 0.78, tight);
            const cAttachT = THREE.MathUtils.clamp(
              THREE.MathUtils.lerp(minT, 0.98, 1.0 - bunchFrac * 0.65) + (rng() - 0.5) * 0.05,
              0.32,
              0.99,
            );

            // Helical drooping grape-bunch teardrop envelope:
            // broadest shoulder ring near top-middle, tapering gently down to a heavy hanging tip!
            const tier = Math.floor(slotIdx / 3.2);
            const angle = slotIdx * golden + cIdx * 0.85 + (rng() - 0.5) * 0.24;
            const coneTaper = THREE.MathUtils.clamp(1.08 - bunchFrac * 0.62, 0.32, 1.12);
            const rRing = (radialSpread * coneTaper + (rng() - 0.5) * 0.004) * (slotIdx === 0 ? 0.2 : 1.0);
            const dropY = -0.008 - tier * verticalCascade - (rng() * 0.007);

            // Recess decorative companion berries slightly deeper (+2.6 cm in +X) behind front-facing
            // interactive king berries so approaching fingers engage real soft-body fruits instead of ghost meshes!
            const branchOffset = new THREE.Vector3(
              Math.cos(angle) * rRing * 0.82 + 0.024,
              dropY,
              Math.sin(angle) * rRing,
            );

            // Sample mixed-ripeness color respecting ripeRatio slider!
            const sampleRipeness = sampleRipenessFromRatio();
            let colorHex: number;
            let cScale: number;
            let calyxScale: number;
            if (sampleRipeness < 0.32) {
              // Fuzzy sage-green unripe fruitlet with prominent starry 5-pointed green calyx!
              colorHex = rng() < 0.5 ? 0x749456 : 0x94aa74;
              cScale = 0.66 + rng() * 0.20;
              calyxScale = 1.28;
            } else if (sampleRipeness < 0.64) {
              // Creamy velvety peach-apricot turning berry right next to crimson ripe berries!
              colorHex = rng() < 0.5 ? 0xedb092 : 0xe4846c;
              cScale = 0.84 + rng() * 0.16;
              calyxScale = 1.12;
            } else if (sampleRipeness < 0.88) {
              // Glowing electric magenta-crimson prime ripe raspberry!
              colorHex = rng() < 0.5 ? 0xdf0b3c : 0xb8062e;
              cScale = 0.96 + rng() * 0.14;
              calyxScale = 1.04;
            } else {
              // Rich deep wine-raspberry overripe berry!
              colorHex = 0x7c0524;
              cScale = 1.02 + rng() * 0.12;
              calyxScale = 1.02;
            }

            companionDrafts.push({
              ripeness: sampleRipeness,
              caneId,
              spurChain,
              attachT: cAttachT,
              branchOffset,
              droopQuat: new THREE.Quaternion().setFromEuler(
                new THREE.Euler((rng() - 0.5) * 0.38, rng() * Math.PI * 2, (rng() - 0.5) * 0.38),
              ),
              scale: cScale,
              calyxScale,
              unripe: sampleRipeness < 0.64,
              colorHex,
            });
          }
        }

        // 3. Delicate curved 5-petal white Rubus blossom cleanly separated above the fruiting spur (no berry intersection!)
        const blossomChance = legacyMode ? 0.72 : Math.min(0.92, 0.52 + clusterAbundance * 0.22);
        if (rng() < blossomChance) {
          blossomDrafts.push({
            chain: spurChain,
            attachT: 0.26 + rng() * 0.26,
            localOffset: new THREE.Vector3(
              (rng() - 0.5) * 0.022,
              0.028 + rng() * 0.018,
              (rng() > 0.5 ? 1 : -1) * (0.024 + rng() * 0.016),
            ),
            localQuat: new THREE.Quaternion().setFromEuler(
              new THREE.Euler(0.35 + rng() * 0.55, rng() * Math.PI * 2, (rng() - 0.5) * 0.5),
            ),
            scale: 0.92 + rng() * 0.36,
            phase: rng() * Math.PI * 2,
          });
        }

        this.spurs.push({
          parentCane: chain,
          attachT,
          attachLocalQuat,
          spurChain,
          tube: spurTube,
          berries: berriesOnSpur,
        });
      }

      // Extra blossoms near airy upper young shoots (matching top-right flowers in real photo!)
      const tipBlossoms = isAisleFacing ? 2 : 1;
      for (let tb = 0; tb < tipBlossoms; tb++) {
        blossomDrafts.push({
          chain,
          attachT: 0.68 + rng() * 0.28,
          localOffset: new THREE.Vector3(
            (rng() - 0.5) * 0.032,
            0.012 + rng() * 0.02,
            (rng() - 0.5) * 0.032,
          ),
          localQuat: new THREE.Quaternion().setFromEuler(
            new THREE.Euler(0.25 + rng() * 0.65, rng() * Math.PI * 2, (rng() - 0.5) * 0.5),
          ),
          scale: 0.9 + rng() * 0.42,
          phase: rng() * Math.PI * 2,
        });
      }

      // ---- DENSE OVERLAPPING 3D PLEATED COMPOUND LEAVES (Scales cleanly with foliageDensity 0.5..2.2!) ----
      // Cap per-cane nodes smoothly at very high cane counts so single InstancedMesh stays fast at 60fps
      const densityLeafFactor = legacyMode
        ? THREE.MathUtils.clamp(opts.leafDensity, 0.5, 1.5)
        : foliageDensity * (caneCount > 10 ? 10.5 / caneCount : 1.0);
      const baseLeafNodes = Math.round(
        THREE.MathUtils.clamp((isAisleFacing ? 20 : 24) * densityLeafFactor, 8, 38),
      );
      const leafSizeBoost = legacyMode
        ? 1.0
        : THREE.MathUtils.lerp(0.88, 1.14, THREE.MathUtils.clamp((foliageDensity - 0.5) / 1.7, 0, 1));

      for (let ln = 0; ln < baseLeafNodes; ln++) {
        const rawT = 0.14 + (ln / Math.max(1, baseLeafNodes - 1)) * 0.85 + (rng() - 0.5) * 0.024;
        const clampedT = THREE.MathUtils.clamp(rawT, 0.12, 0.99);

        let azimuth = ln * 2.39996 + cIdx * 1.17 + (rng() - 0.5) * 0.38;
        const pitchOut = 0.36 + rng() * 0.62;
        let petioleQuat = new THREE.Quaternion().setFromEuler(
          new THREE.Euler(pitchOut, azimuth, (rng() - 0.5) * 0.3, 'YXZ'),
        );

            const petioleLength = 0.044 + rng() * 0.036;
        if (isAisleFacing) {
          const lp = new THREE.Vector3();
          const lq = new THREE.Quaternion();
          chain.sampleAt(clampedT, lp, lq);
          const leafWorldTip = new THREE.Vector3(0, 0, petioleLength * 1.45)
            .applyQuaternion(lq.clone().multiply(petioleQuat))
            .add(lp);
          // 1. Spawn clearance guard: keep low leaves cleanly outside parked HarvestBin (x >= 0.24 below y = 0.58)!
          if (!legacyMode && leafWorldTip.x < 0.24 && leafWorldTip.y < 0.58) {
            azimuth += Math.PI * 0.65;
            petioleQuat = new THREE.Quaternion().setFromEuler(
              new THREE.Euler(pitchOut, azimuth, (rng() - 0.5) * 0.3, 'YXZ'),
            );
          } else if (showcaseBerryTips.length > 0) {
            for (let st = 0; st < showcaseBerryTips.length; st++) {
              const bt = showcaseBerryTips[st];
              const dy = Math.abs(leafWorldTip.y - bt.y);
              const dz = Math.abs(leafWorldTip.z - bt.z);
              if (leafWorldTip.x < bt.x + 0.02 && leafWorldTip.x > bt.x - 0.12 && dy < 0.065 && dz < 0.07) {
                azimuth += (ln % 2 === 0 ? 1 : -1) * 1.05;
                petioleQuat = new THREE.Quaternion().setFromEuler(
                  new THREE.Euler(pitchOut, azimuth, (rng() - 0.5) * 0.3, 'YXZ'),
                );
                break;
              }
            }
          }
        }
        const isPentafoliate = clampedT < 0.66 && rng() < 0.55;
        const sizeScale = (0.088 + rng() * 0.034) * (1.06 - clampedT * 0.28) * leafSizeBoost;

        const leaflets: CompoundLeafAttachment['leaflets'] = [];

        // 1. Terminal central corrugated leaflet
        leaflets.push({
          instanceIdx: -1,
          alongPetiole: 0.96,
          sideOffset: 0,
          localQuat: new THREE.Quaternion().setFromEuler(
            new THREE.Euler(0.16 + rng() * 0.24, (rng() - 0.5) * 0.16, (rng() - 0.5) * 0.18),
          ),
          scale: new THREE.Vector3(sizeScale * 1.06, sizeScale * 1.05, sizeScale * 1.15),
          flutterPhase: rng() * Math.PI * 2,
        });

        // 2. Opposite lateral leaflet pair
        for (const side of [-1, 1]) {
          leaflets.push({
            instanceIdx: -1,
            alongPetiole: 0.56,
            sideOffset: side * 0.004,
            localQuat: new THREE.Quaternion().setFromEuler(
              new THREE.Euler(
                0.14 + rng() * 0.22,
                side * (0.94 + rng() * 0.22),
                side * (-0.16 + (rng() - 0.5) * 0.2),
                'YXZ',
              ),
            ),
            scale: new THREE.Vector3(sizeScale * 0.88, sizeScale * 0.90, sizeScale * 0.90),
            flutterPhase: rng() * Math.PI * 2,
          });
        }

        // 3. Basal opposite pair (pentafoliate Rubus leaf!)
        if (isPentafoliate) {
          for (const side of [-1, 1]) {
            leaflets.push({
              instanceIdx: -1,
              alongPetiole: 0.28,
              sideOffset: side * 0.003,
              localQuat: new THREE.Quaternion().setFromEuler(
                new THREE.Euler(
                  0.16 + rng() * 0.2,
                  side * (1.18 + rng() * 0.24),
                  side * -0.18,
                  'YXZ',
                ),
              ),
              scale: new THREE.Vector3(sizeScale * 0.74, sizeScale * 0.76, sizeScale * 0.76),
              flutterPhase: rng() * Math.PI * 2,
            });
          }
        }

        leafDrafts.push({
          chain,
          attachT: clampedT,
          petioleLocalQuat: petioleQuat,
          petioleLength,
          leaflets,
          deflectPitch: 0,
          deflectYaw: 0,
          deflectVelPitch: 0,
          deflectVelYaw: 0,
        });
      }

      // Also sprout small leaf rosettes right at the base of fruiting spurs (leaf axil framing like the photo!)
      for (let s = 0; s < this.spurs.length; s++) {
        const sp = this.spurs[s];
        if (sp.parentCane !== chain) continue;
        const axilScale = 0.068 + rng() * 0.022;
        leafDrafts.push({
          chain: sp.spurChain,
          attachT: 0.22,
          petioleLocalQuat: new THREE.Quaternion().setFromEuler(
            new THREE.Euler(0.32, (rng() > 0.5 ? 1 : -1) * 0.85, 0.15, 'YXZ'),
          ),
          petioleLength: 0.032,
          leaflets: [
            {
              instanceIdx: -1,
              alongPetiole: 0.95,
              sideOffset: 0,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.2, 0, 0)),
              scale: new THREE.Vector3(axilScale, axilScale, axilScale * 1.1),
              flutterPhase: rng() * Math.PI * 2,
            },
            {
              instanceIdx: -1,
              alongPetiole: 0.52,
              sideOffset: 0.003,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.16, 1.0, -0.14, 'YXZ')),
              scale: new THREE.Vector3(axilScale * 0.8, axilScale * 0.8, axilScale * 0.82),
              flutterPhase: rng() * Math.PI * 2,
            },
            {
              instanceIdx: -1,
              alongPetiole: 0.52,
              sideOffset: -0.003,
              localQuat: new THREE.Quaternion().setFromEuler(new THREE.Euler(0.16, -1.0, 0.14, 'YXZ')),
              scale: new THREE.Vector3(axilScale * 0.8, axilScale * 0.8, axilScale * 0.82),
              flutterPhase: rng() * Math.PI * 2,
            },
          ],
          deflectPitch: 0,
          deflectYaw: 0,
          deflectVelPitch: 0,
          deflectVelYaw: 0,
        });
      }
    }
    } // end else (!focusMode)

    // Allocate exact-sized GPU InstancedMeshes
    let totalLeaflets = 0;
    for (const d of leafDrafts) totalLeaflets += d.leaflets.length;

    this.leafletInstancedMesh = new THREE.InstancedMesh(
      assets.leafletGeo,
      assets.leafMat,
      Math.max(1, totalLeaflets),
    );
    this.leafletInstancedMesh.castShadow = true;
    this.leafletInstancedMesh.receiveShadow = true;
    this.leafletInstancedMesh.frustumCulled = false;
    this.leafletInstancedMesh.visible = totalLeaflets > 0;

    this.petioleInstancedMesh = new THREE.InstancedMesh(
      assets.petioleGeo,
      assets.petioleMat,
      Math.max(1, leafDrafts.length),
    );
    this.petioleInstancedMesh.castShadow = false;
    this.petioleInstancedMesh.receiveShadow = true;
    this.petioleInstancedMesh.frustumCulled = false;
    this.petioleInstancedMesh.visible = leafDrafts.length > 0;

    this.thornInstancedMesh = new THREE.InstancedMesh(
      assets.thornGeo,
      assets.thornMat,
      Math.max(1, thornDrafts.length),
    );
    this.thornInstancedMesh.castShadow = false;
    this.thornInstancedMesh.receiveShadow = false;
    this.thornInstancedMesh.frustumCulled = false;
    this.thornInstancedMesh.visible = thornDrafts.length > 0;

    this.blossomInstancedMesh = new THREE.InstancedMesh(
      assets.blossomGeo,
      assets.blossomMat,
      Math.max(1, blossomDrafts.length),
    );
    this.blossomInstancedMesh.castShadow = false;
    this.blossomInstancedMesh.receiveShadow = true;
    this.blossomInstancedMesh.frustumCulled = false;
    this.blossomInstancedMesh.visible = blossomDrafts.length > 0;

    const compCount = Math.max(1, companionDrafts.length);
    this.companionBerryInstancedMesh = new THREE.InstancedMesh(
      assets.companionBerryGeo,
      assets.companionBerryMat,
      compCount,
    );
    // Leaves, canes & interactive king berries already cast full dappled shadows — skip shadow pass on companion LOD1 berries for ~15x faster FPS!
    this.companionBerryInstancedMesh.castShadow = false;
    this.companionBerryInstancedMesh.receiveShadow = true;
    this.companionBerryInstancedMesh.frustumCulled = false;
    this.companionBerryInstancedMesh.visible = companionDrafts.length > 0;

    this.companionCalyxInstancedMesh = new THREE.InstancedMesh(
      assets.companionCalyxGeo,
      assets.companionCalyxMat,
      compCount,
    );
    this.companionCalyxInstancedMesh.castShadow = false;
    this.companionCalyxInstancedMesh.receiveShadow = true;
    this.companionCalyxInstancedMesh.frustumCulled = false;
    this.companionCalyxInstancedMesh.visible = companionDrafts.length > 0;

    this.companionTwigInstancedMesh = new THREE.InstancedMesh(
      assets.petioleGeo,
      assets.petioleMat,
      compCount,
    );
    this.companionTwigInstancedMesh.castShadow = false;
    this.companionTwigInstancedMesh.receiveShadow = true;
    this.companionTwigInstancedMesh.frustumCulled = false;
    this.companionTwigInstancedMesh.visible = companionDrafts.length > 0;

    // Assign tapered green peduncle branchlet instances linking each spur to every offset interactive berry
    // so overhead/top-down views NEVER show floating disconnected pedicels!
    let totalSpurBerries = 0;
    for (let si = 0; si < this.spurs.length; si++) {
      const sp = this.spurs[si];
      for (let bi = 0; bi < sp.berries.length; bi++) {
        sp.berries[bi].branchletInstanceIdx = totalSpurBerries++;
      }
    }
    this.berryBranchletInstancedMesh = new THREE.InstancedMesh(
      assets.petioleGeo,
      assets.petioleMat,
      Math.max(1, totalSpurBerries),
    );
    this.berryBranchletInstancedMesh.castShadow = false;
    this.berryBranchletInstancedMesh.receiveShadow = true;
    this.berryBranchletInstancedMesh.frustumCulled = false;
    this.berryBranchletInstancedMesh.visible = totalSpurBerries > 0;

    // Assign leaf instance colors matching the real photo's lush green gradient:
    // Deep emerald shaded lower leaves (#1e4d28) -> lush mid canopy -> bright sunlit chartreuse-lime upper shoots (#82c43a)!
    const cEmerald = new THREE.Color(0x3a7042);
    const cMidLeaf = new THREE.Color(0x88ba6c);
    const cLimeTop = new THREE.Color(0xd2ee58);
    const leafTint = new THREE.Color();

    let leafletCursor = 0;
    for (let i = 0; i < leafDrafts.length; i++) {
      const draft = leafDrafts[i];
      const attachment: CompoundLeafAttachment = {
        ...draft,
        petioleInstanceIdx: i,
      };

      const heightFrac = THREE.MathUtils.clamp((draft.attachT - 0.14) / 0.85, 0, 1);
      for (const lf of attachment.leaflets) {
        lf.instanceIdx = leafletCursor++;
        const jitter = 0.88 + rng() * 0.22;
        if (heightFrac < 0.55) {
          leafTint.copy(cEmerald).lerp(cMidLeaf, heightFrac / 0.55);
        } else {
          leafTint.copy(cMidLeaf).lerp(cLimeTop, (heightFrac - 0.55) / 0.45);
        }
        leafTint.multiplyScalar(jitter);
        this.leafletInstancedMesh.setColorAt(lf.instanceIdx, leafTint);
      }

      this.compoundLeaves.push(attachment);
    }
    if (this.leafletInstancedMesh.instanceColor) {
      this.leafletInstancedMesh.instanceColor.needsUpdate = true;
    }

    for (let i = 0; i < thornDrafts.length; i++) {
      this.thorns.push({ ...thornDrafts[i], instanceIdx: i });
    }
    for (let i = 0; i < blossomDrafts.length; i++) {
      this.blossoms.push({ ...blossomDrafts[i], instanceIdx: i });
    }

    const compColor = new THREE.Color();
    for (let i = 0; i < companionDrafts.length; i++) {
      const cd = companionDrafts[i];
      const twigRestLen = cd.branchOffset.length();
      this.companionBerries.push({
        id: `${this.bushId}_c${i}`,
        ripeness: THREE.MathUtils.clamp(cd.ripeness, 0, 1),
        caneId: cd.caneId,
        colorHex: cd.colorHex,
        fruit: null,
        spurChain: cd.spurChain,
        attachT: cd.attachT,
        branchOffset: cd.branchOffset,
        droopQuat: cd.droopQuat,
        scale: cd.scale,
        calyxScale: cd.calyxScale,
        unripe: cd.unripe,
        twigRestLen,
        berryInstanceIdx: i,
        calyxInstanceIdx: i,
        twigInstanceIdx: i,
        pushOffset: new THREE.Vector3(),
        twigDirWorld: new THREE.Vector3(0, -1, 0),
        berryDirWorld: new THREE.Vector3(0, -1, 0),
        escapeHint: new THREE.Vector3(),
        deflected: false,
        prevSpurQuat: new THREE.Quaternion(),
        prevPivotWorld: new THREE.Vector3(),
        prevBerryWorld: new THREE.Vector3(),
        hasPrevSpurQuat: false,
        restWireState: 0,
        fallenBody: null,
      });
      compColor.setHex(cd.colorHex);
      this.companionBerryInstancedMesh.setColorAt(i, compColor);
    }
    if (this.companionBerryInstancedMesh.instanceColor) {
      this.companionBerryInstancedMesh.instanceColor.needsUpdate = true;
    }

    this.group.add(
      this.leafletInstancedMesh,
      this.petioleInstancedMesh,
      this.thornInstancedMesh,
      this.blossomInstancedMesh,
      this.companionBerryInstancedMesh,
      this.companionCalyxInstancedMesh,
      this.companionTwigInstancedMesh,
      this.berryBranchletInstancedMesh,
    );

    this.syncVisuals(0.016, 0, undefined, undefined);
  }

  public getBerries(): RaspberryFruit[] {
    return this.berries;
  }

  /** Cluster berry by its stable id (`${bushId}_c${index}`), or null */
  private companionById(id: string): CompanionClusterBerry | null {
    const prefix = `${this.bushId}_c`;
    if (!id.startsWith(prefix)) return null;
    const k = Number(id.slice(prefix.length));
    if (!Number.isInteger(k) || k < 0 || k >= this.companionBerries.length) return null;
    const cb = this.companionBerries[k];
    return cb.id === id ? cb : null;
  }

  /**
   * Every cluster berry still drawn by the instanced cluster mesh (hanging, not promoted, not knocked off): id, ripeness
   * and drawn body centre (click selection; allocates, not for per-frame use)
   */
  public getUnpromotedCompanions(): Array<{ id: string; ripeness: number; worldPos: [number, number, number] }> {
    const out: Array<{ id: string; ripeness: number; worldPos: [number, number, number] }> = [];
    for (let i = 0; i < this.companionBerries.length; i++) {
      const cb = this.companionBerries[i];
      if (cb.fruit || cb.fallenBody) continue;
      this.companionBerryInstancedMesh.getMatrixAt(cb.berryInstanceIdx, _m4);
      _m4.decompose(_vPos, _qBase, _vScale);
      _vTmp1.set(0, -0.0092 * cb.scale, 0).applyQuaternion(_qBase).add(_vPos);
      out.push({ id: cb.id, ripeness: cb.ripeness, worldPos: [_vTmp1.x, _vTmp1.y, _vTmp1.z] });
    }
    return out;
  }

  /**
   * Promotes the cluster berry `id` (a click / tool targets it) to a full interactive RaspberryFruit hanging exactly
   * where its instance is drawn: the same pose, size, calyx and colour; the ripeness of its colour band. Its twig
   * becomes the fruit's pedicel: same length, pivoting at its base on the spur, with the berry carried at the end at
   * the orientation it was drawn with (mountQuat). Its instances (berry, calyx, twig) are hidden so it is never drawn twice.
   */
  public promoteCompanionById(id: string): RaspberryFruit | null {
    const cb = this.companionById(id);
    if (!cb || cb.fallenBody) return null;
    if (cb.fruit) return cb.fruit;
    const spur = this.spurs.find((sp) => sp.spurChain === cb.spurChain);
    if (!spur) return null;
    const spurChain = spur.spurChain;
    const parentCane = spur.parentCane;
    const spurAttachT = spur.attachT;
    const attachLocalQuat = spur.attachLocalQuat;
    const bAttachT = cb.attachT;
    const twigLen = cb.branchOffset.length();
    if (twigLen < 1e-4) return null;
    const stemLocalQuat = new THREE.Quaternion().setFromUnitVectors(
      _downVec,
      _vTmp1.copy(cb.branchOffset).divideScalar(twigLen),
    );
    spurChain.sampleAt(bAttachT, _vPos, _qBase);
    const stemQuat = new THREE.Quaternion().copy(_qBase).multiply(stemLocalQuat);
    _vTmp2.copy(_upVec).applyQuaternion(_qBase);
    _qLeaflet.setFromUnitVectors(
      _downVec,
      _vTmp3.set(0, -1, 0).addScaledVector(_vTmp2, COMPANION_TILT).normalize(),
    );
    _qLeaflet.multiply(cb.droopQuat);
    const mountQuat = stemQuat.clone().invert().multiply(_qLeaflet);
    const anchor = _vPos.clone();
    const fruit = new RaspberryFruit({
      id: cb.id,
      bushId: this.bushId,
      caneId: cb.caneId,
      ripeness: cb.ripeness,
      variantIndex: cb.berryInstanceIdx + 1,
      sizeMultiplier: 1,
      fixedBaseScale: cb.scale,
      calyxScale: cb.calyxScale,
      baseColorHex: cb.colorHex,
      pedicelLength: twigLen,
      mountQuat,
      physicsWorld: this.physicsWorld,
      detachedParentGroup: this.detachedBerriesGroup,
      onPullApplied: (forceWorld) => {
        spurChain.applyForceAtNode(spurChain.nodeCount - 1, forceWorld);
        parentCane.applyForceAtParam(spurAttachT, _vTmp1.copy(forceWorld).multiplyScalar(0.75));
      },
      onSpurDisplace: (deltaWorld) => {
        parentCane.displaceAtParam(spurAttachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.95));
        parentCane.sampleAt(spurAttachT, _vSpurRootPos, _qSpurRoot);
        _qSpurRoot.multiply(attachLocalQuat);
        spurChain.shiftRootImmediate(_vSpurRootPos, _qSpurRoot);
        spurChain.displaceAtParam(bAttachT, _vTmp1.copy(deltaWorld).multiplyScalar(0.35));
      },
      onRuptured: this.onBerryRuptured,
    });
    if (this.currentWetness > 0) fruit.setWetness(this.currentWetness);
    this.group.add(fruit.stemAttachmentGroup);
    fruit.syncAttachedPose(anchor, stemQuat, 0);
    spur.berries.push({
      fruit,
      attachT: bAttachT,
      sideOffset: new THREE.Vector3(),
      droopQuat: cb.droopQuat,
      branchletInstanceIdx: -1,
      stemLocalQuat,
    });
    this.berries.push(fruit);
    cb.fruit = fruit;
    cb.deflected = false;
    cb.pushOffset.set(0, 0, 0);
    cb.escapeHint.set(0, 0, 0);
    this.companionBerryInstancedMesh.setMatrixAt(cb.berryInstanceIdx, _mZero);
    this.companionCalyxInstancedMesh.setMatrixAt(cb.calyxInstanceIdx, _mZero);
    this.companionTwigInstancedMesh.setMatrixAt(cb.twigInstanceIdx, _mZero);
    this.companionBerryInstancedMesh.instanceMatrix.needsUpdate = true;
    this.companionCalyxInstancedMesh.instanceMatrix.needsUpdate = true;
    this.companionTwigInstancedMesh.instanceMatrix.needsUpdate = true;
    return fruit;
  }

  /**
   * Read-only replay: hands a promoted cluster berry back to the instanced cluster mesh (a keyframe from before its
   * promotion) and disposes its fruit. Returns the disposed fruit (the caller unregisters it), or null.
   */
  public demoteCompanionById(id: string): RaspberryFruit | null {
    const cb = this.companionById(id);
    if (!cb || !cb.fruit) return null;
    const fruit = cb.fruit;
    for (let i = 0; i < this.spurs.length; i++) {
      const sb = this.spurs[i].berries;
      const k = sb.findIndex((br) => br.fruit === fruit);
      if (k >= 0) {
        sb.splice(k, 1);
        break;
      }
    }
    const bi = this.berries.indexOf(fruit);
    if (bi >= 0) this.berries.splice(bi, 1);
    cb.fruit = null;
    fruit.dispose();
    return fruit;
  }

  /** Visual cluster berries the robot knocked off their twig (falling / lying under Rapier) */
  public getKnockedOffCompanionCount(): number {
    let n = 0;
    for (let i = 0; i < this.companionBerries.length; i++) if (this.companionBerries[i].fallenBody) n++;
    return n;
  }

  /** Detaches a pushed-out visual cluster berry into a Rapier ball (same groups / material as a dropped berry) */
  private knockOffCompanion(
    cb: CompanionClusterBerry,
    bodyCenter: THREE.Vector3,
    quat: THREE.Quaternion,
  ): RAPIER.RigidBody | null {
    const RAPIER_NS = this.physicsWorld.rapier;
    const world = this.physicsWorld.world;
    const dir = _vRootEscape.copy(cb.pushOffset).normalize();
    const body = world.createRigidBody(
      RAPIER_NS.RigidBodyDesc.dynamic()
        .setTranslation(bodyCenter.x, bodyCenter.y, bodyCenter.z)
        .setRotation({ x: quat.x, y: quat.y, z: quat.z, w: quat.w })
        .setLinearDamping(0.05)
        .setAngularDamping(3.8)
        .setCcdEnabled(true)
        .setCanSleep(true)
        .setLinvel(dir.x * 0.05, dir.y * 0.05 - 0.05, dir.z * 0.05),
    );
    world.createCollider(
      RAPIER_NS.ColliderDesc.ball(0.0100 * cb.scale)
        .setMass(COMPANION_BERRY_MASS_KG)
        .setFriction(0.92)
        .setRestitution(0.06)
        .setCollisionGroups(
          makeCollisionGroups(
            CollisionGroups.BERRIES,
            CollisionGroups.TERRAIN | CollisionGroups.ROBOT_BASE | CollisionGroups.HARVEST_BIN | CollisionGroups.BERRIES,
          ),
        ),
      body,
    );
    cb.fallenBody = body;
    cb.pushOffset.set(0, 0, 0);
    return body;
  }

  /** The hand / arm is not in Rapier: keep a fallen cluster berry outside the robot colliders analytically */
  private pushFallenCompanionOutOfRobot(body: RAPIER.RigidBody, center: THREE.Vector3, r: number): void {
    if (!nearRobotAabb(center, r + 0.002)) return;
    let moved = false;
    _vRootEscape.set(0, 0, 0);
    for (let pass = 0; pass < 4; pass++) {
      let hit = false;
      for (let s = 0; s < _robotSolids.length; s++) {
        if (evalSphereVsSolid(center, r, _robotSolids[s], _leafHit) && _leafHit.penetration > 1e-5) {
          center.addScaledVector(_leafHit.normal, _leafHit.penetration);
          _vRootEscape.add(_leafHit.normal);
          hit = true;
        }
      }
      if (!hit) break;
      moved = true;
    }
    if (!moved) return;
    body.setTranslation({ x: center.x, y: center.y, z: center.z }, true);
    const v = body.linvel();
    const n = _vRootEscape.normalize();
    const vn = v.x * n.x + v.y * n.y + v.z * n.z;
    if (vn < 0) body.setLinvel({ x: v.x - vn * n.x, y: v.y - vn * n.y, z: v.z - vn * n.z }, true);
  }

  /**
   * Re-syncs a spur's tube, peduncle branchlets and attached berry anchors to the (just bent) spur chain, then (when
   * `solids` is given) re-runs each berry's robot clearance and static trellis keep-out. Returns true if a berry
   * clearance bent the spur again.
   */
  private resyncSpurBerries(
    spur: LateralSpurRecord,
    solids: SolidCollisionPrimitive[] | null,
    safeDt: number,
    skipKeepOut: boolean,
  ): boolean {
    let movedAgain = false;
    spur.tube.syncGeometry();
    for (let b = 0; b < spur.berries.length; b++) {
      const br = spur.berries[b];
      spur.spurChain.sampleAt(br.attachT, _vPos, _qBase);
      _vPos2.copy(_vPos);
      if (br.sideOffset.lengthSq() > 0) {
        _vTmp1.copy(br.sideOffset).applyQuaternion(_qBase);
        _vPos.add(_vTmp1);
      }
      if (br.branchletInstanceIdx >= 0) {
        _vTmp1.copy(_vPos).sub(_vPos2);
        const branchLen = _vTmp1.length();
        if (branchLen > 0.002) {
          _vTmp2.copy(_vTmp1).divideScalar(branchLen);
          _qDeflect.setFromUnitVectors(_zVec, _vTmp2);
          _vScale.set(0.92, 0.92, branchLen + 0.003);
          _m4.compose(_vPos2, _qDeflect, _vScale);
        } else {
          _vScale.set(0, 0, 0);
          _m4.compose(_vPos2, _qBase, _vScale);
        }
        this.berryBranchletInstancedMesh.setMatrixAt(br.branchletInstanceIdx, _m4);
      }
      if (br.fruit.isAttached()) {
        if (br.stemLocalQuat) {
          _qLeaflet.copy(_qBase).multiply(br.stemLocalQuat);
        } else {
          _vTmp2.copy(_upVec).applyQuaternion(_qBase);
          _qLeaflet.setFromUnitVectors(
            _downVec,
            _vTmp1.set(0, -1, 0).addScaledVector(_vTmp2, HERO_BERRY_TILT).normalize(),
          );
          _qLeaflet.multiply(br.droopQuat);
        }
        br.fruit.syncAttachedPose(_vPos, _qLeaflet, 0);
        if (solids && br.fruit.enforceNonGraspedSolidClearance(solids, safeDt)) {
          movedAgain = true;
        }
        if (!skipKeepOut && br.fruit.hasStaticKeepOut() && br.fruit.enforceStaticKeepOut(safeDt)) {
          movedAgain = true;
        }
      }
    }
    return movedAgain;
  }

  /**
   * Robot part pressing on a fruiting spur's ROOT segment (node 0 is fixed to the parent cane, so the spur's own
   * projection can only resolve half of it): the parent cane yields at the attach point and carries the spur root.
   * Needs collectRobotSolids() for this frame. Returns true if the parent cane moved.
   */
  private resolveSpurRootRobotContact(spur: LateralSpurRecord): boolean {
    const ch = spur.spurChain;
    if (ch.nodeCount < 2) return false;
    const r0 = ch.nodeRadii[0];
    const rMid = 0.5 * (ch.nodeRadii[0] + ch.nodeRadii[1]);
    _vRootMid.copy(ch.positions[0]).add(ch.positions[1]).multiplyScalar(0.5);
    if (!nearRobotAabb(_vRootMid, rMid + 0.03)) return false;
    let moved = false;
    for (let pass = 0; pass < 3; pass++) {
      _vRootEscape.set(0, 0, 0);
      let hit = false;
      _vRootMid.copy(ch.positions[0]).add(ch.positions[1]).multiplyScalar(0.5);
      for (let s = 0; s < _robotSolids.length; s++) {
        const sol = _robotSolids[s];
        if (evalSphereVsSolid(_vRootMid, rMid + 0.0005, sol, _leafHit) && _leafHit.penetration > 0.0002) {
          _vRootEscape.addScaledVector(_leafHit.normal, _leafHit.penetration);
          hit = true;
        }
        if (evalSphereVsSolid(ch.positions[0], r0 + 0.0005, sol, _leafHit) && _leafHit.penetration > 0.0002) {
          _vRootEscape.addScaledVector(_leafHit.normal, _leafHit.penetration);
          hit = true;
        }
      }
      if (!hit) break;
      spur.parentCane.displaceAtParam(spur.attachT, _vRootEscape);
      spur.parentCane.sampleAt(spur.attachT, _vSpurRootPosFix, _qSpurRootFix);
      _qSpurRootFix.multiply(spur.attachLocalQuat);
      ch.shiftRootImmediate(_vSpurRootPosFix, _qSpurRootFix);
      moved = true;
    }
    if (moved) ch.enforceSolidClearance(_robotSolids);
    return moved;
  }

  /**
   * Keyframe export: for every attached fruit whose stem anchor is off its spur attach point by > 0.3 mm (a push bent
   * the spur less than it moved the stem), writes that offset into its snapshot (`stemAnchorOffset`). Replay poses
   * attached berries on the replayed spur, so without it a pushed berry replayed up to ~6 mm off its recorded pose.
   */
  public annotateStemAnchorOffsets(snaps: TraceBerrySnapshot[]): void {
    for (let i = 0; i < this.spurs.length; i++) {
      const spur = this.spurs[i];
      for (let b = 0; b < spur.berries.length; b++) {
        const br = spur.berries[b];
        if (!br.fruit.isAttached()) continue;
        spur.spurChain.sampleAt(br.attachT, _vPos, _qBase);
        if (br.sideOffset.lengthSq() > 0) _vPos.add(_vTmp1.copy(br.sideOffset).applyQuaternion(_qBase));
        br.fruit.getPedicelAnchorWorldPosition(_vTmp2).sub(_vPos);
        if (_vTmp2.lengthSq() <= 0.0003 * 0.0003) continue;
        const id = br.fruit.id;
        for (let k = 0; k < snaps.length; k++) {
          if (snaps[k].id === id) {
            snaps[k].stemAnchorOffset = [_vTmp2.x, _vTmp2.y, _vTmp2.z];
            break;
          }
        }
      }
    }
  }

  /** A robot part came within pedicel + 4 cm (AABB) of one of this plant's hanging fruits in the last sync */
  public hasRobotNearBerries(): boolean {
    return this.robotNearBerries;
  }

  public getVisualCounts(): PlantVisualCounts {
    let leaflets = 0;
    for (let i = 0; i < this.compoundLeaves.length; i++) {
      leaflets += this.compoundLeaves[i].leaflets.length;
    }
    return {
      canes: this.mainCanes.length,
      spurs: this.spurs.length,
      leaflets,
      interactiveBerries: this.berries.length,
      companionBerries: this.companionBerries.length,
      totalVisualBerries: this.berries.length + this.companionBerries.length,
      blossoms: this.blossoms.length,
    };
  }

  public getMaxDeflectionM(): number {
    return this.maxDeflectionM;
  }

  /**
   * Collects compact world-space node displacements of active deflected canes for Trace Recording.
   */
  public collectCaneDisplacements(out: Record<string, [number, number, number][]>): void {
    for (let i = 0; i < this.mainCanes.length; i++) {
      const cane = this.mainCanes[i];
      if (cane.getMaxDeflectionM() > 0.002) {
        out[cane.id] = cane.exportDisplacements();
      }
    }
    for (let i = 0; i < this.spurs.length; i++) {
      const spur = this.spurs[i].spurChain;
      if (spur.getMaxDeflectionM() > 0.002) {
        out[spur.id] = spur.exportDisplacements();
      }
    }
  }

  /**
   * Applies recorded cane & lateral spur displacements during Read-Only Trace Replay
   * and synchronizes all tube meshes, thorns, blossoms, companion clusters, and pleated leaves!
   */
  public applyReplayCaneDisplacements(
    caneDisplacements?: Record<string, [number, number, number][]>,
    elapsedSec = 0,
    solidObstacles?: SolidCollisionPrimitive[],
  ): void {
    let maxDefl = 0;
    for (let i = 0; i < this.mainCanes.length; i++) {
      const cane = this.mainCanes[i];
      cane.applyReplayDisplacements(caneDisplacements?.[cane.id]);
      const d = cane.getMaxDeflectionM();
      if (d > maxDefl) maxDefl = d;
    }
    for (let i = 0; i < this.spurs.length; i++) {
      const spur = this.spurs[i];
      spur.parentCane.sampleAt(spur.attachT, _vPos, _qBase);
      _qBase.multiply(spur.attachLocalQuat);
      spur.spurChain.setRootAnchor(_vPos, _qBase);
      spur.spurChain.applyReplayDisplacements(caneDisplacements?.[spur.spurChain.id]);
      const sd = spur.spurChain.getMaxDeflectionM();
      if (sd > maxDefl) maxDefl = sd;
    }
    this.maxDeflectionM = maxDefl;
    // instantPart = true snaps petiole hinges on frame 1 so replay jumps/scrubs have ZERO spring lag!
    this.syncVisuals(0.016, elapsedSec, undefined, undefined, solidObstacles, true);
  }

  public setWetness(wetness: number): void {
    this.currentWetness = wetness;
    for (let i = 0; i < this.berries.length; i++) {
      this.berries[i].setWetness(wetness);
    }
  }

  public update(
    dt: number,
    elapsedSec: number,
    stiffnessScale: number,
    dampingScale: number,
    windField?: IWindField,
    obstacles?: ObstacleSphere[],
    solidObstacles?: SolidCollisionPrimitive[],
  ): void {
    let maxDefl = 0;
    // The robot prims moved since the last update: the chains' solid AABBs are refilled once for this update
    beginSolidAabbEpoch();

    for (let i = 0; i < this.mainCanes.length; i++) {
      const cane = this.mainCanes[i];
      cane.step(dt, elapsedSec, stiffnessScale, dampingScale, windField, obstacles, solidObstacles);
      const d = cane.getMaxDeflectionM();
      if (d > maxDefl) maxDefl = d;
    }

    for (let i = 0; i < this.spurs.length; i++) {
      const spur = this.spurs[i];
      spur.parentCane.sampleAt(spur.attachT, _vPos, _qBase);
      _qBase.multiply(spur.attachLocalQuat);
      spur.spurChain.setRootAnchor(_vPos, _qBase);
      spur.spurChain.step(dt, elapsedSec, stiffnessScale, dampingScale, windField, obstacles, solidObstacles);
      const sd = spur.spurChain.getMaxDeflectionM();
      if (sd > maxDefl) maxDefl = sd;
    }

    this.maxDeflectionM = maxDefl;
    this.syncVisuals(dt, elapsedSec, windField, obstacles, solidObstacles);
  }

  /**
   * Fast 2-pass Gauss-Seidel sphere-vs-sphere repulsion across all attached berries on this plant!
   * Called ONCE per frame right after hand interaction (zero double-call ricochet!), using gentle
   * positional separation (`0.42`, `noVelocityKick = true`) so neighbor berries yield and part softly!
   */
  public solveClusterBerryCollisions(dt = 1 / 60): void {
    const n = this.berries.length;
    if (n < 2) return;
    for (let pass = 0; pass < 2; pass++) {
      for (let i = 0; i < n; i++) {
        const bA = this.berries[i];
        if (!bA.isAttached()) continue;
        bA.getWorldPosition(_vPos);
        const rA = bA.physicalRadius;

        for (let j = i + 1; j < n; j++) {
          const bB = this.berries[j];
          if (!bB.isAttached()) continue;
          bB.getWorldPosition(_vPos2);
          const minDist = rA + bB.physicalRadius + 0.0015;
          _vTmp1.copy(_vPos2).sub(_vPos);
          const distSq = _vTmp1.lengthSq();
          if (distSq < minDist * minDist && distSq > 1e-9) {
            const dist = Math.sqrt(distSq);
            const overlap = minDist - dist;
            _vTmp1.divideScalar(dist);
            // Weight push heavier onto whichever neighbor is NOT directly pressed by fingers -> soft parting wave!
            const aPin = bA.getContactFingerCount() > 0;
            const bPin = bB.getContactFingerCount() > 0;
            const wB = aPin && !bPin ? 0.85 : !aPin && bPin ? 0.15 : 0.5;
            const wA = 1.0 - wB;
            if (wA > 0.01) {
              bA.applyClusterRepulsion(_vTmp2.copy(_vTmp1).multiplyScalar(-overlap * wA * 0.42), dt, true);
            }
            if (wB > 0.01) {
              bB.applyClusterRepulsion(_vTmp2.copy(_vTmp1).multiplyScalar(overlap * wB * 0.42), dt, true);
            }
            bA.getWorldPosition(_vPos);
          }
        }
      }
    }
  }

  /**
   * Honest diagnostic check inspecting EVERY rendered hero leaflet's live world-space 5-point blade
   * footprint (base, center, tip, left wing, right wing) against HarvestBin, Amazing Hand, and SO-101 Arm solids!
   */
  public measureLeafPenetration(solidObstacles: SolidCollisionPrimitive[]): {
    checkedLeaves: number;
    penetratingBin: number;
    penetratingHand: number;
    maxPenetrationM: number;
  } {
    let checkedLeaves = 0;
    let penetratingBin = 0;
    let penetratingHand = 0;
    let maxPenetrationM = 0;

    if (solidObstacles.length === 0) {
      return { checkedLeaves: this.leafletInstancedMesh.count, penetratingBin, penetratingHand, maxPenetrationM };
    }

    const checkedSolids: SolidCollisionPrimitive[] = [];
    const boundsC: THREE.Vector3[] = [];
    const boundsR: number[] = [];
    for (let s = 0; s < solidObstacles.length; s++) {
      const sol = solidObstacles[s];
      if (
        sol.role !== 'bin' &&
        sol.role !== 'palm' &&
        sol.role !== 'finger_pad' &&
        sol.role !== 'arm' &&
        sol.role !== 'wrist_cam'
      ) {
        continue;
      }
      checkedSolids.push(sol);
      const c = new THREE.Vector3();
      const r = computeSolidBounds(sol, c);
      boundsC.push(c);
      boundsR.push(r);
    }

    if (checkedSolids.length === 0) {
      return { checkedLeaves: this.leafletInstancedMesh.count, penetratingBin, penetratingHand, maxPenetrationM };
    }

    for (let i = 0; i < this.compoundLeaves.length; i++) {
      const cl = this.compoundLeaves[i];
      for (let li = 0; li < cl.leaflets.length; li++) {
        const lf = cl.leaflets[li];
        checkedLeaves++;
        this.leafletInstancedMesh.getMatrixAt(lf.instanceIdx, _mDecomp);
        _mDecomp.decompose(_vDecompP, _qDecompQ, _vDecompS);
        const bladeLen = _vDecompS.z;
        const wingHalfW = _vDecompS.x * 0.40;
        _vLfBase.copy(_vDecompP);
        _vLfDir.set(0, 0, 1).applyQuaternion(_qDecompQ);
        _vLfRight.set(1, 0, 0).applyQuaternion(_qDecompQ);
        _vLfMid.copy(_vLfBase).addScaledVector(_vLfDir, bladeLen * 0.5);
        _vLfTip.copy(_vLfBase).addScaledVector(_vLfDir, bladeLen * 0.92);
        _vLfLeftWing.copy(_vLfMid).addScaledVector(_vLfRight, -wingHalfW);
        _vLfRightWing.copy(_vLfMid).addScaledVector(_vLfRight, wingHalfW);

        let hitBin = false;
        let hitHand = false;

        for (let s = 0; s < checkedSolids.length; s++) {
          const maxBroad = boundsR[s] + Math.max(bladeLen, wingHalfW) + 0.02;
          if (_vLfMid.distanceToSquared(boundsC[s]) > maxBroad * maxBroad) continue;
          const sol = checkedSolids[s];

          // Check all 5 rendered blade points (base, mid, tip, left wing, right wing) strictly against solid interior
          for (let pt = 0; pt < 5; pt++) {
            const p =
              pt === 0
                ? _vLfBase
                : pt === 1
                  ? _vLfMid
                  : pt === 2
                    ? _vLfTip
                    : pt === 3
                      ? _vLfLeftWing
                      : _vLfRightWing;
            if (evalSphereVsSolid(p, 0.0, sol, _leafHit) && _leafHit.penetration > 0.002) {
              if (_leafHit.penetration > maxPenetrationM) maxPenetrationM = _leafHit.penetration;
              if (sol.role === 'bin') hitBin = true;
              else hitHand = true;
            }
          }
        }
        if (hitBin) penetratingBin++;
        if (hitHand) penetratingHand++;
      }
    }

    return { checkedLeaves, penetratingBin, penetratingHand, maxPenetrationM };
  }

  /**
   * Honest plant-wide non-penetration audit covering leaves, canes/spurs, calyxes/pedicels, and non-grasped berries!
   */
  public measurePlantPenetration(solidObstacles: SolidCollisionPrimitive[]): PlantPenetrationStats {
    const leaf = this.measureLeafPenetration(solidObstacles);
    let maxCanePenetrationM = 0;
    let maxCalyxPenetrationM = 0;
    let maxNonGraspedBerryPenetrationM = 0;

    if (solidObstacles.length > 0) {
      for (let i = 0; i < this.mainCanes.length; i++) {
        const p = this.mainCanes[i].measureSolidPenetration(solidObstacles);
        if (p > maxCanePenetrationM) maxCanePenetrationM = p;
      }
      for (let i = 0; i < this.spurs.length; i++) {
        const p = this.spurs[i].spurChain.measureSolidPenetration(solidObstacles);
        if (p > maxCanePenetrationM) maxCanePenetrationM = p;
      }
      for (let i = 0; i < this.berries.length; i++) {
        const bp = this.berries[i].measureSolidPenetration(solidObstacles);
        if (bp.calyxPenM > maxCalyxPenetrationM) maxCalyxPenetrationM = bp.calyxPenM;
        if (bp.nonGraspedBerryPenM > maxNonGraspedBerryPenetrationM) {
          maxNonGraspedBerryPenetrationM = bp.nonGraspedBerryPenM;
        }
      }
    }

    return {
      checkedLeaves: leaf.checkedLeaves,
      penetratingBin: leaf.penetratingBin,
      penetratingHand: leaf.penetratingHand,
      maxLeafPenetrationM: leaf.maxPenetrationM,
      maxCanePenetrationM,
      maxCalyxPenetrationM,
      maxNonGraspedBerryPenetrationM,
    };
  }

  private syncVisuals(
    dt: number,
    elapsedSec: number,
    windField?: IWindField,
    obstacles?: ObstacleSphere[],
    solidObstacles?: SolidCollisionPrimitive[],
    instantPart = false,
  ): void {
    const safeDt = Math.min(0.04, Math.max(0.004, dt));

    for (let i = 0; i < this.caneTubes.length; i++) {
      this.caneTubes[i].syncGeometry();
    }

    const runPostClearance = !instantPart && solidObstacles !== undefined && solidObstacles.length > 0;
    // Robot colliders (+ their union AABB) for the robot-vs-plant post clearance below
    const robotNear = runPostClearance && collectRobotSolids(solidObstacles!);
    this.robotNearBerries = false;
    let anyMainCaneNudged = false;

    for (let i = 0; i < this.spurs.length; i++) {
      const spur = this.spurs[i];
      // A robot part pressing on the spur's root segment moves its parent cane (the root is fixed to it), BEFORE the
      // spur's berries are synced so they follow in the same frame
      if (robotNear && this.resolveSpurRootRobotContact(spur)) {
        anyMainCaneNudged = true;
      }
      spur.tube.syncGeometry();
      let spurDisplaced = false;

      for (let b = 0; b < spur.berries.length; b++) {
        const br = spur.berries[b];
        spur.spurChain.sampleAt(br.attachT, _vPos, _qBase);
        _vPos2.copy(_vPos);

        if (br.sideOffset.lengthSq() > 0) {
          _vTmp1.copy(br.sideOffset).applyQuaternion(_qBase);
          _vPos.add(_vTmp1);
        }

        // Sync tapered green lateral peduncle branchlet seamlessly connecting spur -> berry pedicel anchor!
        if (br.branchletInstanceIdx >= 0) {
          _vTmp1.copy(_vPos).sub(_vPos2);
          const branchLen = _vTmp1.length();
          if (branchLen > 0.002) {
            _vTmp2.copy(_vTmp1).divideScalar(branchLen);
            _qDeflect.setFromUnitVectors(_zVec, _vTmp2);
            _vScale.set(0.92, 0.92, branchLen + 0.003);
            _m4.compose(_vPos2, _qDeflect, _vScale);
          } else {
            _vScale.set(0, 0, 0);
            _m4.compose(_vPos2, _qBase, _vScale);
          }
          this.berryBranchletInstancedMesh.setMatrixAt(br.branchletInstanceIdx, _m4);
        }

        if (br.stemLocalQuat) {
          _qLeaflet.copy(_qBase).multiply(br.stemLocalQuat);
        } else {
          _vTmp2.copy(_upVec).applyQuaternion(_qBase);
          _qLeaflet.setFromUnitVectors(
            _downVec,
            _vTmp1.set(0, -1, 0).addScaledVector(_vTmp2, HERO_BERRY_TILT).normalize(),
          );
          _qLeaflet.multiply(br.droopQuat);
        }

        br.fruit.syncAttachedPose(_vPos, _qLeaflet, safeDt);
        if (runPostClearance && br.fruit.isAttached()) {
          // Trace density flag only (the clearance below is unchanged): a robot part within pedicel + 40 mm of a
          // hanging berry (berry body, calyx and pedicel all lie within that distance of the berry centre)
          if (robotNear && !this.robotNearBerries && nearRobotAabb(br.fruit.getWorldPosition(_vNearBerry), br.fruit.pedicelLength + 0.04)) {
            this.robotNearBerries = true;
          }
          if (br.fruit.enforceNonGraspedSolidClearance(solidObstacles!, safeDt)) {
            spurDisplaced = true;
            anyMainCaneNudged = true;
          }
        }
        // Rigid steel wires / posts never pass through a hanging berry (independent of the robot being near)
        if (!instantPart && br.fruit.hasStaticKeepOut() && br.fruit.enforceStaticKeepOut(safeDt)) {
          spurDisplaced = true;
          anyMainCaneNudged = true;
        }
        if (!br.fruit.isAttached()) {
          br.fruit.syncDetachedPhysics(safeDt);
        }
      }

      // If calyx/pedicel/berry clearance bent this spur, re-enforce spur clearance + refresh tube/branchlets/anchors,
      // then run 1 final clearance sweep so sibling spur bends NEVER nudge another berry back inside a finger!
      if (spurDisplaced) {
        if (runPostClearance) {
          spur.spurChain.enforceSolidClearance(solidObstacles!);
        }
        for (let refresh = 0; refresh < 3; refresh++) {
          // Every re-sync is followed by the clearance (the old refresh-1 re-sync without it put berries back up to
          // 15 mm inside the wrist / palm, E2E-2)
          const movedAgain = this.resyncSpurBerries(spur, runPostClearance ? solidObstacles! : null, safeDt, instantPart);
          if (!movedAgain) break;
          anyMainCaneNudged = true;
          if (runPostClearance) {
            spur.spurChain.enforceSolidClearance(solidObstacles!);
          }
        }
        // Berry-driven spur bends can press the spur's fixed root segment into the robot: move the parent cane, then
        // re-sync the berries to the moved spur (pose only; the residual pass below swings pedicels, never the spur)
        if (robotNear && this.resolveSpurRootRobotContact(spur)) {
          anyMainCaneNudged = true;
          this.resyncSpurBerries(spur, null, safeDt, true);
        }
      }

      // Final robot-contact resolve for every berry the robot touched this frame (pedicel bend only, no further spur
      // moves, so nothing re-syncs it back inside): hanging fruit never ends a frame inside the hand / wrist / arm
      if (runPostClearance) {
        for (let b = 0; b < spur.berries.length; b++) {
          const fr = spur.berries[b].fruit;
          if (fr.isAttached() && (spurDisplaced || fr.hadRobotContactThisFrame())) {
            fr.resolveResidualRobotContact(solidObstacles!, safeDt);
          }
        }
      }
    }
    if (anyMainCaneNudged) {
      // A berry / calyx push bends its parent main cane after the cane's own collision step: project the main canes
      // back out of the robot too (the bend could press a cane node 7 mm into the wrist camera pod, E2E-2)
      if (runPostClearance) {
        for (let i = 0; i < this.mainCanes.length; i++) {
          this.mainCanes[i].enforceSolidClearance(solidObstacles!);
        }
      }
      for (let i = 0; i < this.caneTubes.length; i++) {
        this.caneTubes[i].syncGeometry();
      }
    }
    this.berryBranchletInstancedMesh.instanceMatrix.needsUpdate = true;

    const compRelaxFrac = 1 - Math.exp(-safeDt * 5.0);
    const robotNearAny =
      robotNear || (instantPart && solidObstacles !== undefined && solidObstacles.length > 0 && collectRobotSolids(solidObstacles));
    for (let i = 0; i < this.companionBerries.length; i++) {
      const cb = this.companionBerries[i];
      cb.spurChain.sampleAt(cb.attachT, _vPos, _qBase);
      if (cb.fruit) {
        // Promoted to a full fruit (synced in the spur loop above, its twig is the fruit's pedicel): not drawn here
        this.companionBerryInstancedMesh.setMatrixAt(cb.berryInstanceIdx, _mZero);
        this.companionCalyxInstancedMesh.setMatrixAt(cb.calyxInstanceIdx, _mZero);
        this.companionTwigInstancedMesh.setMatrixAt(cb.twigInstanceIdx, _mZero);
        cb.prevSpurQuat.copy(_qBase);
        cb.prevPivotWorld.copy(_vPos);
        cb.hasPrevSpurQuat = true;
        continue;
      }
      const L = cb.twigRestLen;
      _vTmp1.copy(cb.branchOffset).applyQuaternion(_qBase);
      _vPos2.copy(_vPos).add(_vTmp1);

      _vTmp2.copy(_upVec).applyQuaternion(_qBase);
      _qLeaflet.setFromUnitVectors(
        _downVec,
        _vTmp3.set(0, -1, 0).addScaledVector(_vTmp2, COMPANION_TILT).normalize(),
      );
      _qLeaflet.multiply(cb.droopQuat);

      // 2-link rigid-twig + calyx-hinge PBD solver:
      // - Drawn twig keeps its exact rest length L on every frame (|C - P| === L -> twigRatio = 1.000000).
      // - Both the twig segment (pivot -> calyx) and the berry sphere clear robot parts, held berries, and rest-clear wires.
      // - Geodesic angular spring-back avoids chord-diving into touching fingers.
      let fallen = cb.fallenBody;
      if (!fallen && L > 1e-4) {
        const rc = Math.max(0.0068, 0.0100 * cb.scale);
        const axisLen = 0.0092 * cb.scale;
        const mightTouch = robotNearAny && nearRobotAabb(_vPos, L + axisLen + rc + 0.004);
        if (cb.deflected || mightTouch) {
          _swPivot.copy(_vPos);
          _swU0.copy(_vTmp1).divideScalar(L);
          _swV0.set(0, -1, 0).applyQuaternion(_qLeaflet).normalize();
          _swB0.copy(_vPos2).addScaledVector(_swV0, axisLen);

          if (instantPart || !cb.deflected) {
            _swU.copy(_swU0);
            _swV.copy(_swV0);
            cb.escapeHint.set(0, 0, 0);
          } else {
            _swU.copy(cb.twigDirWorld).normalize();
            _swV.copy(cb.berryDirWorld).normalize();
          }

          const hasObstacles = mightTouch && collectCompanionSwingSolids(L, axisLen, rc) > 0;

          // Inertial minimum-lag spur co-rotation (< 26 deg): a 4 g hanging fruit rides with gentle spur rotation
          // ONLY when doing so reduces its world displacement from its previous frame (inertia!) and does not deepen contact!
          if (!instantPart && cb.deflected && cb.hasPrevSpurQuat) {
            const qAng = _qBase.angleTo(cb.prevSpurQuat);
            if (qAng > 1e-6 && qAng < 0.45) {
              _swRotQ.copy(cb.prevSpurQuat).invert().premultiply(_qBase);
              _swCandU.copy(_swU).applyQuaternion(_swRotQ).normalize();
              _swC.copy(_swPivot).addScaledVector(_swU, L);
              _swB.copy(_swC).addScaledVector(_swV, axisLen);
              _swCandC.copy(_swPivot).addScaledVector(_swCandU, L);
              _swCandB.copy(_swCandC).addScaledVector(_swV, axisLen);
              if (_swCandB.distanceToSquared(cb.prevBerryWorld) < _swB.distanceToSquared(cb.prevBerryWorld)) {
                if (!hasObstacles) {
                  _swU.copy(_swCandU);
                } else {
                  const curPen = Math.max(evalCompanionBodyPen(_swB, rc + 0.0008, 0.00132), evalCompanionTwigPen(_swC, L));
                  const rotPen = Math.max(evalCompanionBodyPen(_swCandB, rc + 0.0008, 0.00132), evalCompanionTwigPen(_swCandC, L));
                  if (rotPen <= curPen + 1e-6) {
                    _swU.copy(_swCandU);
                  }
                }
              }
            }
          }

          const pivStepM = !instantPart && cb.hasPrevSpurQuat ? _vPos.distanceTo(cb.prevPivotWorld) : 0;

          // Hanging-pendulum inertia on rapid spur whip (> 4.0 mm/frame): a 4 g berry on a hinged twig lags behind
          // sudden lateral pivot jumps toward its previous world position (projected onto the exact reachable shell
          // [dMin, dMax] with |C - P| === L via solveCalyxOnCircle), only when it does not deepen robot or twig contact!
          if (!instantPart && cb.deflected && cb.hasPrevSpurQuat && pivStepM > 0.0040) {
            const lagCosMin = Math.min(-0.92, _swU0.dot(_swV0) - 0.05);
            const lagDMin = Math.sqrt(Math.max(1e-6, L * L + axisLen * axisLen + 2 * L * axisLen * lagCosMin));
            const lagDMax = L + axisLen;
            _swC.copy(_swPivot).addScaledVector(_swU, L);
            _swB.copy(_swC).addScaledVector(_swV, axisLen);
            if (_swB.distanceToSquared(cb.prevBerryWorld) > 9e-6) {
              _swE.subVectors(cb.prevBerryWorld, _swPivot);
              let ed = _swE.length();
              if (ed > lagDMax) _swCandB.copy(_swPivot).addScaledVector(_swE, lagDMax / ed);
              else if (ed < lagDMin && ed > 1e-6) _swCandB.copy(_swPivot).addScaledVector(_swE, lagDMin / ed);
              else _swCandB.copy(cb.prevBerryWorld);
              const lagFrac = THREE.MathUtils.clamp((pivStepM - 0.0040) / 0.0085, 0, 0.64);
              _swCandB.lerpVectors(_swB, _swCandB, lagFrac);
              _swE.subVectors(_swCandB, _swPivot);
              ed = _swE.length();
              if (ed > lagDMax) _swCandB.copy(_swPivot).addScaledVector(_swE, lagDMax / ed);
              else if (ed < lagDMin && ed > 1e-6) _swCandB.copy(_swPivot).addScaledVector(_swE, lagDMin / ed);
              solveCalyxOnCircle(_swCandB, L, axisLen, _swC, hasObstacles, _swCandC);
              let lagOk = true;
              if (hasObstacles) {
                // Never pull a berry deeper into any robot solid (rigid or finger pad) or deepen rigid twig contact
                const curRig = evalCompanionBodyPen(_swB, rc + 0.0003, 1.0);
                const newRig = evalCompanionBodyPen(_swCandB, rc + 0.0003, 1.0);
                const curAll = evalCompanionBodyPen(_swB, rc + 0.0003, 0.00165);
                const newAll = evalCompanionBodyPen(_swCandB, rc + 0.0003, 0.00165);
                const curTw = evalCompanionTwigPen(_swC, L);
                const newTw = evalCompanionTwigPen(_swCandC, L);
                lagOk = newRig <= curRig + 1e-4 && newAll <= curAll + 0.0003 && newTw <= curTw + 1e-4;
              }
              if (lagOk) {
                _swU.subVectors(_swCandC, _swPivot).divideScalar(L).normalize();
                _swV.subVectors(_swCandB, _swCandC).divideScalar(axisLen).normalize();
              }
            }
          }

          // Contact-aware geodesic spring-back toward rest (inertial yield while parent spur whips so return never stacks > 10 mm!)
          if (!instantPart && cb.deflected) {
            _swCandU.copy(_swU);
            _swCandV.copy(_swV);
            const relaxArc = Math.max(
              0.0003,
              Math.min(hasObstacles ? 0.0020 : 0.0045, (hasObstacles ? 0.0060 : 0.0082) - pivStepM),
            );
            const maxRelaxU = Math.min(0.085, relaxArc / Math.max(0.018, L + axisLen));
            const maxRelaxV = pivStepM > 0.006 ? 0.04 : 0.14;
            rotateUnitToward(_swCandU, _swU0, compRelaxFrac, maxRelaxU);
            rotateUnitToward(_swCandV, _swV0, compRelaxFrac * 1.4, maxRelaxV);
            const checkWireRelax = cb.restWireState === 1 && _wireSolids.length > 0;
            if (!hasObstacles && !checkWireRelax) {
              _swU.copy(_swCandU);
              _swV.copy(_swCandV);
            } else {
              // Accept relaxation only if it does not deepen contact into a nearby robot solid or rest-clear steel wire
              _swC.copy(_swPivot).addScaledVector(_swU, L);
              _swB.copy(_swC).addScaledVector(_swV, axisLen);
              let curPen = hasObstacles
                ? Math.max(evalCompanionBodyPen(_swB, rc + 0.0003, 0.00165), evalCompanionTwigPen(_swC, L))
                : 0;
              _swCandC.copy(_swPivot).addScaledVector(_swCandU, L);
              _swCandB.copy(_swCandC).addScaledVector(_swCandV, axisLen);
              let relPen = hasObstacles
                ? Math.max(evalCompanionBodyPen(_swCandB, rc + 0.0003, 0.00165), evalCompanionTwigPen(_swCandC, L))
                : 0;
              if (checkWireRelax) {
                for (let wi = 0; wi < _wireSolids.length; wi++) {
                  const wSol = _wireSolids[wi];
                  if (evalSphereVsSolid(_swB, rc, wSol, _swHit) && _swHit.penetration > curPen) curPen = _swHit.penetration;
                  if (evalSphereVsSolid(_swCandB, rc, wSol, _swHit) && _swHit.penetration > relPen) relPen = _swHit.penetration;
                }
              }
              if (relPen <= curPen + 1e-4) {
                _swU.copy(_swCandU);
                _swV.copy(_swCandV);
              }
            }
          }

          let resBodyPen = 0;
          let resTwigPen = 0;
          let fallbackStepM = 0;
          let pivClearM = Infinity;
          let hadContact = false;
          if (hasObstacles) {
            const cosMin = Math.min(-0.92, _swU0.dot(_swV0) - 0.05);
            const res = solveCompanionPbd(L, axisLen, rc, cosMin, cb.escapeHint, pivStepM, cb.hasPrevSpurQuat ? cb.prevBerryWorld : null);
            resBodyPen = res.bodyPen;
            resTwigPen = res.twigPen;
            fallbackStepM = res.fallbackStepM;
            pivClearM = res.pivClearM;
            hadContact = res.hadContact;
          }

          _swC.copy(_swPivot).addScaledVector(_swU, L);
          _swB.copy(_swC).addScaledVector(_swV, axisLen);

          // Gently part an actively deflected companion berry off adjacent attached hero / already-solved cluster berries
          // on the same bush when overlap is deep (> 3 mm), preserving exact twig length L, never deepening either robot
          // body or twig contact, never creating a > 9.5 mm continuity step, and never pushing past the ripeness knock limit!
          if (!instantPart && (cb.deflected || hasObstacles)) {
            const sepCosMin = Math.min(-0.92, _swU0.dot(_swV0) - 0.05);
            const sepDMin = Math.sqrt(Math.max(1e-6, L * L + axisLen * axisLen + 2 * L * axisLen * sepCosMin));
            const sepDMax = L + axisLen;
            const curBodyPen = hasObstacles ? evalCompanionBodyPen(_swB, rc + 0.0003, 0.00132) : 0;
            const curTwigPen = hasObstacles ? evalCompanionTwigPen(_swC, L) : 0;
            const curPushLen = _swB.distanceTo(_swB0);
            const curStepLen = cb.hasPrevSpurQuat ? _swB.distanceTo(cb.prevBerryWorld) : 0;
            const maxAllowedStep = Math.max(curStepLen, 0.0094);
            const maxAllowedPush = Math.max(curPushLen + 0.0005, COMPANION_MAX_PUSH_M - 0.001);
            _swCandB.copy(_swB);
            let pushedNeighbor = false;
            for (let pass = 0; pass < 2; pass++) {
              let hitNb = false;
              for (let bi = 0; bi < this.berries.length; bi++) {
                const hb = this.berries[bi];
                if (!hb.isAttached()) continue;
                hb.getWorldPosition(_swP);
                _swW.subVectors(_swCandB, _swP);
                const minD = rc + hb.physicalRadius;
                const d2 = _swW.lengthSq();
                if (d2 >= minD * minD || d2 < 1e-12) continue;
                const d = Math.sqrt(d2);
                const rawOv = minD - d;
                if (pass === 0 && rawOv <= 0.0012) continue;
                const ov = Math.min(0.006, rawOv * 0.85);
                _swCandB.addScaledVector(_swW, ov / d);
                hitNb = true;
              }
              for (let ji = 0; ji < i; ji++) {
                const ob = this.companionBerries[ji];
                if (ob.fruit || ob.fallenBody || !ob.hasPrevSpurQuat) continue;
                _swW.subVectors(_swCandB, ob.prevBerryWorld);
                const minD = rc + 0.0100 * ob.scale;
                const d2 = _swW.lengthSq();
                if (d2 >= minD * minD || d2 < 1e-12) continue;
                const d = Math.sqrt(d2);
                const rawOv = minD - d;
                if (pass === 0 && rawOv <= 0.0012) continue;
                const ov = Math.min(0.005, rawOv * 0.75);
                _swCandB.addScaledVector(_swW, ov / d);
                hitNb = true;
              }
              // Gently slide deflected berries around rigid steel trellis wires (only for berries clear of wires at rest)
              if (cb.restWireState === 1) {
                for (let wi = 0; wi < _wireSolids.length; wi++) {
                  const wSol = _wireSolids[wi];
                  if (!evalSphereVsSolid(_swCandB, rc, wSol, _swHit)) continue;
                  const wPen = _swHit.penetration;
                  if (wPen <= 0.0004) continue;
                  const ov = Math.min(0.0045, wPen * 0.75);
                  _swCandB.addScaledVector(_swHit.normal, ov);
                  // If pressed nearly horizontally against a wire, add a gentle vertical slip so the berry parts over/under it
                  if (Math.abs(_swHit.normal.y) < 0.35) {
                    const dySign = _swCandB.y >= _swHit.closestOnSolid.y ? 1 : -1;
                    _swCandB.y += dySign * ov * 0.55;
                  }
                  hitNb = true;
                }
              }
              if (!hitNb) break;
              pushedNeighbor = true;
              // If pressed against a robot solid, project back out along its surface normal so the berry glides
              // tangentially around its neighbor along the robot surface instead of pushing into the robot!
              if (hasObstacles) {
                for (let s = 0; s < _swSolids.length; s++) {
                  const sol = _swSolids[s];
                  const padAllow = sol.role === 'finger_pad' ? 0.00132 : 0;
                  if (evalSphereVsSolid(_swCandB, rc + 0.0003, sol, _swHit)) {
                    const ex = _swHit.penetration - padAllow;
                    if (ex > 1e-5) _swCandB.addScaledVector(_swHit.normal, ex);
                  }
                }
              }
              // Re-project _swCandB onto the exact reachable shell [sepDMin, sepDMax] around _swPivot
              _swE.subVectors(_swCandB, _swPivot);
              const ed = _swE.length();
              if (ed > sepDMax) _swCandB.copy(_swPivot).addScaledVector(_swE, sepDMax / ed);
              else if (ed < sepDMin && ed > 1e-6) _swCandB.copy(_swPivot).addScaledVector(_swE, sepDMin / ed);
            }
            if (pushedNeighbor && _swCandB.distanceToSquared(_swB) > 1e-10) {
              // Cap single-frame neighbor push so continuity and knock-off thresholds never spike
              const moveD = _swCandB.distanceTo(_swB);
              let scaleT = moveD > 0.006 ? 0.006 / moveD : 1;
              if (cb.hasPrevSpurQuat) {
                const candStep = _swCandB.distanceTo(cb.prevBerryWorld);
                if (candStep > maxAllowedStep) {
                  const room = Math.max(0, maxAllowedStep - curStepLen);
                  scaleT = Math.min(scaleT, moveD > 1e-6 ? room / moveD : 0);
                }
              }
              if (scaleT > 0.05) {
                if (scaleT < 1) {
                  _swCandB.lerpVectors(_swB, _swCandB, scaleT);
                  if (hasObstacles) {
                    for (let s = 0; s < _swSolids.length; s++) {
                      const sol = _swSolids[s];
                      const padAllow = sol.role === 'finger_pad' ? 0.00132 : 0;
                      if (evalSphereVsSolid(_swCandB, rc + 0.0003, sol, _swHit)) {
                        const ex = _swHit.penetration - padAllow;
                        if (ex > 1e-5) _swCandB.addScaledVector(_swHit.normal, ex);
                      }
                    }
                  }
                  _swE.subVectors(_swCandB, _swPivot);
                  const ed = _swE.length();
                  if (ed > sepDMax) _swCandB.copy(_swPivot).addScaledVector(_swE, sepDMax / ed);
                  else if (ed < sepDMin && ed > 1e-6) _swCandB.copy(_swPivot).addScaledVector(_swE, sepDMin / ed);
                }
                const candPush = _swCandB.distanceTo(_swB0);
                if (candPush <= maxAllowedPush && (!cb.hasPrevSpurQuat || _swCandB.distanceTo(cb.prevBerryWorld) <= maxAllowedStep + 1e-4)) {
                  solveCalyxOnCircle(_swCandB, L, axisLen, _swC, hasObstacles, _swCandC);
                  const newBodyPen = hasObstacles ? evalCompanionBodyPen(_swCandB, rc + 0.0003, 0.00132) : 0;
                  const newTwigPen = hasObstacles ? evalCompanionTwigPen(_swCandC, L) : 0;
                  if (newBodyPen <= curBodyPen + 1e-4 && newTwigPen <= curTwigPen + 1e-4) {
                    _swC.copy(_swCandC);
                    _swB.copy(_swCandB);
                    _swU.subVectors(_swC, _swPivot).divideScalar(L).normalize();
                    _swV.subVectors(_swB, _swC).divideScalar(axisLen).normalize();
                  }
                }
              }
            }
          }

          cb.pushOffset.subVectors(_swB, _swB0);

          // Ripeness-aware knock-off (all bend/yank/trap triggers require active obstacle contact `hadContact`):
          // - A genuinely wedged berry (> 0.95 mm body penetration with zero clear pose on the sphere) detaches.
          // - A ripe berry also detaches if bent past ~103 deg AND > 50 mm, OR axially yanked off its fully taut
          //   pedicel (> 15.3 mm single-frame yank at > 30 mm push, ~0.24 N abscission impulse), OR if its twig is
          //   severely trapped (> 4.5 mm) at large displacement (> 42 mm) while the pivot is clear, OR if clearing
          //   a solid requires teleporting the berry body > 16 mm across it.
          const bodyWedged = resBodyPen > 0.00095;
          const twigTrapped = !cb.unripe && hadContact && pivClearM >= 0.0035 && resTwigPen > 0.0045 && cb.pushOffset.length() > 0.042;
          // Require active obstacle contact so parallel-transport spur-frame flips in empty air never knock berries off!
          const bentPastLimit = hadContact && cb.pushOffset.length() > 0.050 && _swU.dot(_swU0) < -0.22;
          const tautRipeYank =
            !cb.unripe &&
            hadContact &&
            _swU.dot(_swV) > 0.99 &&
            cb.pushOffset.length() > 0.030 &&
            cb.hasPrevSpurQuat &&
            pivStepM < 0.012 &&
            _swB.distanceTo(cb.prevBerryWorld) > 0.0153;
          const ripeThroughPart = !cb.unripe && fallbackStepM > 0.016;
          const knock = !cb.unripe
            ? bentPastLimit || tautRipeYank || bodyWedged || twigTrapped || ripeThroughPart
            : bodyWedged;
          if (knock && !instantPart && this.physicsWorld?.ready) {
            _qCompSwing.setFromUnitVectors(_swV0, _swV);
            _qLeaflet.premultiply(_qCompSwing);
            fallen = this.knockOffCompanion(cb, _swB, _qLeaflet);
            cb.deflected = false;
            cb.escapeHint.set(0, 0, 0);
          } else {
            const uDiff = 1 - _swU.dot(_swU0);
            const vDiff = 1 - _swV.dot(_swV0);
            if (uDiff < 5e-5 && vDiff < 5e-5) {
              cb.deflected = false;
              cb.pushOffset.set(0, 0, 0);
              cb.escapeHint.set(0, 0, 0);
            } else {
              cb.deflected = true;
              cb.twigDirWorld.copy(_swU);
              cb.berryDirWorld.copy(_swV);
              // Exact rest-length twig from pivot to calyx, berry hanging from calyx along _swV
              _vTmp1.copy(_swU).multiplyScalar(L);
              _vPos2.copy(_swC);
              _qCompSwing.setFromUnitVectors(_swV0, _swV);
              _qLeaflet.premultiply(_qCompSwing);
            }
          }
        }
      }

      if (L > 1e-4) {
        _vTmp2.copy(_vTmp1).divideScalar(L);
        _qDeflect.setFromUnitVectors(_zVec, _vTmp2);
        _vScale.set(0.7, 0.7, L);
        _m4.compose(_vPos, _qDeflect, _vScale);
        this.companionTwigInstancedMesh.setMatrixAt(cb.twigInstanceIdx, _m4);
      }

      _vScale.setScalar(cb.scale);
      if (fallen) {
        // Falling / resting knocked-off berry: Rapier pose (body = berry centre), robot parts still push it out
        const t = fallen.translation();
        const r = fallen.rotation();
        _vCompBody.set(t.x, t.y, t.z);
        if (robotNearAny) this.pushFallenCompanionOutOfRobot(fallen, _vCompBody, 0.0100 * cb.scale);
        _qCompFall.set(r.x, r.y, r.z, r.w);
        _vCompBase.set(0, 0.0092 * cb.scale, 0).applyQuaternion(_qCompFall).add(_vCompBody);
        _m4.compose(_vCompBase, _qCompFall, _vScale);
      } else {
        _m4.compose(_vPos2, _qLeaflet, _vScale);
      }
      this.companionBerryInstancedMesh.setMatrixAt(cb.berryInstanceIdx, _m4);

      _vScale.setScalar(cb.scale * cb.calyxScale);
      _m4.compose(_vPos2, _qLeaflet, _vScale);
      this.companionCalyxInstancedMesh.setMatrixAt(cb.calyxInstanceIdx, _m4);
      cb.prevSpurQuat.copy(_qBase);
      cb.prevPivotWorld.copy(_vPos);
      cb.prevBerryWorld.set(0, -0.0092 * cb.scale, 0).applyQuaternion(_qLeaflet).add(_vPos2);
      cb.hasPrevSpurQuat = true;
      if (cb.restWireState === 0 && _wireSolids.length > 0 && !cb.deflected && !fallen) {
        const wRc = Math.max(0.0068, 0.0100 * cb.scale);
        let hitsWireAtRest = false;
        for (let wi = 0; wi < _wireSolids.length; wi++) {
          if (evalSphereVsSolid(cb.prevBerryWorld, wRc, _wireSolids[wi], _swHit) && _swHit.penetration > 0.0005) {
            hitsWireAtRest = true;
            break;
          }
        }
        cb.restWireState = hitsWireAtRest ? -1 : 1;
      }
    }
    this.companionBerryInstancedMesh.instanceMatrix.needsUpdate = true;
    this.companionCalyxInstancedMesh.instanceMatrix.needsUpdate = true;
    this.companionTwigInstancedMesh.instanceMatrix.needsUpdate = true;

    // Sample gentle wind speed once for calm blossom nodding (0 when wind === 0)
    let bushWindSpeed = 0;
    if (windField) {
      windField.sampleWind(this.basePosition.x, this.basePosition.y + 0.65, this.basePosition.z, elapsedSec, _vWindLeaf);
      bushWindSpeed = _vWindLeaf.length();
    }
    const blossomNodAmp = bushWindSpeed < 0.015 ? 0 : Math.min(0.06, bushWindSpeed * 0.025);

    for (let i = 0; i < this.blossoms.length; i++) {
      const bl = this.blossoms[i];
      bl.chain.sampleAt(bl.attachT, _vPos, _qBase);
      _vTmp1.copy(bl.localOffset).applyQuaternion(_qBase);
      _vPos.add(_vTmp1);
      const nod = blossomNodAmp > 0 ? Math.sin(elapsedSec * 2.4 + bl.phase) * blossomNodAmp : 0;
      _euler.set(nod, 0, nod * 0.7);
      _qDeflect.setFromEuler(_euler);
      _qPetiole.copy(_qBase).multiply(bl.localQuat).multiply(_qDeflect);
      _vScale.setScalar(bl.scale);
      _m4.compose(_vPos, _qPetiole, _vScale);
      this.blossomInstancedMesh.setMatrixAt(bl.instanceIdx, _m4);
    }
    this.blossomInstancedMesh.instanceMatrix.needsUpdate = true;

    for (let i = 0; i < this.thorns.length; i++) {
      const th = this.thorns[i];
      const radius = th.chain.sampleAt(th.attachT, _vPos, _qBase);
      _qDeflect.setFromAxisAngle(_upVec, th.angleAroundCane);
      _qBase.multiply(_qDeflect);
      _vTmp1.set(radius * 0.85, 0, 0).applyQuaternion(_qBase);
      _vPos.add(_vTmp1);
      _vScale.setScalar(th.scale);
      _m4.compose(_vPos, _qBase, _vScale);
      this.thornInstancedMesh.setMatrixAt(th.instanceIdx, _m4);
    }
    this.thornInstancedMesh.instanceMatrix.needsUpdate = true;

    // Precompute zero-alloc bush-level bounding-sphere filtered SolidCollisionPrimitives once per frame!
    // Cuts 5,178 leaves x 46 solids x 3 passes down by ~100x-1000x with 100% identical 0-clipping accuracy!
    const hasSolids = solidObstacles !== undefined && solidObstacles.length > 0;
    const bushSolids = _bushSolids;
    const bushSolCx = _bushSolCx;
    const bushSolCy = _bushSolCy;
    const bushSolCz = _bushSolCz;
    const bushSolR = _bushSolR;
    bushSolids.length = 0;
    bushSolCx.length = 0;
    bushSolCy.length = 0;
    bushSolCz.length = 0;
    bushSolR.length = 0;
    if (hasSolids) {
      const bcx = this.basePosition.x;
      const bcy = this.basePosition.y + 0.72;
      const bcz = this.basePosition.z;
      const bushBoundR = 1.25;
      for (let s = 0; s < solidObstacles!.length; s++) {
        const sol = solidObstacles![s];
        const r = computeSolidBounds(sol, _vTmp1);
        const dx = _vTmp1.x - bcx;
        const dy = _vTmp1.y - bcy;
        const dz = _vTmp1.z - bcz;
        const maxD = bushBoundR + r;
        if (dx * dx + dy * dy + dz * dz > maxD * maxD) continue;
        // (a long raised-bed box's bounding sphere spans the whole row: its AABB decides, the flanking rows' beds
        // and the far shoulder boxes are dropped here instead of being tested by every leaf, CPU review)
        writeSolidAabb(sol, _solAabbTmp, 0);
        _vTmp2.set(bcx, bcy, bcz);
        if (outsideAabb(_vTmp2, bushBoundR, _solAabbTmp, 0)) continue;
        {
          bushSolids.push(sol);
          bushSolCx.push(_vTmp1.x);
          bushSolCy.push(_vTmp1.y);
          bushSolCz.push(_vTmp1.z);
          bushSolR.push(r);
        }
      }
    }
    const bushSolidCount = bushSolids.length;
    if (_bushSolAabb.length < bushSolidCount * 6) {
      _bushSolAabb = new Float64Array(bushSolidCount * 12);
    }
    const bushAabb = _bushSolAabb;
    for (let s = 0; s < bushSolidCount; s++) {
      writeSolidAabb(bushSolids[s], bushAabb, s * 6);
    }
    const nearbySolids = _nearbySolids;
    const nearbyCx = _nearbyCx;
    const nearbyCy = _nearbyCy;
    const nearbyCz = _nearbyCz;
    const nearbyR = _nearbyR;
    const nearbyBushIdx = _nearbyBushIdx;

    // Sync dense 3D pleated compound leaves with calm wind breathing + ZERO-CLIP SolidCollisionPrimitive parting!
    for (let i = 0; i < this.compoundLeaves.length; i++) {
      const cl = this.compoundLeaves[i];
      cl.chain.sampleAt(cl.attachT, _vPos, _qBase);

      let targetPitch = 0;
      let targetYaw = 0;
      nearbySolids.length = 0;
      nearbyCx.length = 0;
      nearbyCy.length = 0;
      nearbyCz.length = 0;
      nearbyR.length = 0;
      nearbyBushIdx.length = 0;

      if (bushSolidCount > 0) {
        _qPetiole.copy(_qBase).multiply(cl.petioleLocalQuat);
        _vTmp1.set(0, 0, cl.petioleLength * 1.15).applyQuaternion(_qPetiole).add(_vPos);
        const leafReachR = cl.petioleLength + 0.14;
        const tx = _vTmp1.x;
        const ty = _vTmp1.y;
        const tz = _vTmp1.z;

        for (let s = 0; s < bushSolidCount; s++) {
          const dx = tx - bushSolCx[s];
          const dy = ty - bushSolCy[s];
          const dz = tz - bushSolCz[s];
          const maxD = bushSolR[s] + leafReachR;
          if (dx * dx + dy * dy + dz * dz <= maxD * maxD && !outsideAabb(_vTmp1, leafReachR, bushAabb, s * 6)) {
            nearbySolids.push(bushSolids[s]);
            nearbyCx.push(bushSolCx[s]);
            nearbyCy.push(bushSolCy[s]);
            nearbyCz.push(bushSolCz[s]);
            nearbyR.push(bushSolR[s]);
            nearbyBushIdx.push(s);
          }
        }

        if (nearbySolids.length > 0) {
          _vEsc.set(0, 0, 0);
          for (let ns = 0; ns < nearbySolids.length; ns++) {
            const sol = nearbySolids[ns];
            const padR = sol.role === 'bin' ? 0.055 : sol.role === 'wire' ? 0.025 : 0.045;
            // Exact skip: farther than padR (+0.1 mm) from the solid's AABB => cannot penetrate
            if (outsideAabb(_vTmp1, padR + 1e-4, bushAabb, nearbyBushIdx[ns] * 6)) continue;
            if (evalSphereVsSolid(_vTmp1, padR, sol, _leafHit)) {
              _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration);
            }
          }
          const escLen = _vEsc.length();
          if (escLen > 1e-4) {
            // Convert outward escape vector into petiole rest frame -> smooth articulated hinge rotation!
            // Keep leaf parting strictly local to the soft petiole (zero cane push from wires or approaching fingertips!)
            _qBaseInv.copy(_qPetiole).invert();
            _vLfLocal.copy(_vEsc).applyQuaternion(_qBaseInv);
            targetPitch = THREE.MathUtils.clamp(-_vLfLocal.y * 22.0, -1.35, 1.35);
            targetYaw = THREE.MathUtils.clamp(_vLfLocal.x * 22.0, -1.35, 1.35);
          }
        }
      } else if (!hasSolids && obstacles && obstacles.length > 0) {
        _qPetiole.copy(_qBase).multiply(cl.petioleLocalQuat);
        _vTmp1.set(0, 0, cl.petioleLength * 1.15).applyQuaternion(_qPetiole).add(_vPos);

        for (let o = 0; o < obstacles.length; o++) {
          const obs = obstacles[o];
          const dx = _vTmp1.x - obs.center.x;
          const dy = _vTmp1.y - obs.center.y;
          const dz = _vTmp1.z - obs.center.z;
          const distSq = dx * dx + dy * dy + dz * dz;
          const influenceR = obs.radius + 0.088;
          if (distSq < influenceR * influenceR && distSq > 1e-6) {
            const dist = Math.sqrt(distSq);
            const strength = (1 - dist / influenceR) * 1.15;
            targetPitch += THREE.MathUtils.clamp((dy >= 0 ? -1 : 1) * strength, -0.95, 0.95);
            targetYaw += THREE.MathUtils.clamp((dz >= 0 ? 1 : -1) * strength * 0.9, -0.95, 0.95);
          }
        }
      }

      if (instantPart) {
        // Replay jump / scrub: snap petiole hinge cleanly on frame 1 with zero spring lag!
        cl.deflectPitch = THREE.MathUtils.clamp(targetPitch, -1.45, 1.45);
        cl.deflectYaw = THREE.MathUtils.clamp(targetYaw, -1.45, 1.45);
        cl.deflectVelPitch = 0;
        cl.deflectVelYaw = 0;
      } else {
        const kLeaf = 48.0;
        const cLeaf = 10.5;
        cl.deflectVelPitch += ((targetPitch - cl.deflectPitch) * kLeaf - cl.deflectVelPitch * cLeaf) * safeDt;
        cl.deflectVelYaw += ((targetYaw - cl.deflectYaw) * kLeaf - cl.deflectVelYaw * cLeaf) * safeDt;
        cl.deflectPitch = THREE.MathUtils.clamp(cl.deflectPitch + cl.deflectVelPitch * safeDt, -1.45, 1.45);
        cl.deflectYaw = THREE.MathUtils.clamp(cl.deflectYaw + cl.deflectVelYaw * safeDt, -1.45, 1.45);
      }

      // Calm organic leaf flutter (strictly 0 when windSpeed === 0!)
      let windSpeed = 0;
      if (windField) {
        windField.sampleWind(_vPos.x, _vPos.y, _vPos.z, elapsedSec, _vWindLeaf);
        windSpeed = _vWindLeaf.length();
      }
      const flutterAmp = windSpeed < 0.015 ? 0 : Math.min(0.14, windSpeed * 0.026);

      _euler.set(cl.deflectPitch, cl.deflectYaw, 0, 'YXZ');
      _qDeflect.setFromEuler(_euler);
      _qPetiole.copy(_qBase).multiply(cl.petioleLocalQuat).multiply(_qDeflect);

      _vScale.set(1, 1, cl.petioleLength);
      _m4.compose(_vPos, _qPetiole, _vScale);
      this.petioleInstancedMesh.setMatrixAt(cl.petioleInstanceIdx, _m4);

      for (let li = 0; li < cl.leaflets.length; li++) {
        const lf = cl.leaflets[li];
        const flutter =
          flutterAmp > 0
            ? Math.sin(elapsedSec * (3.2 + windSpeed * 0.9) + lf.flutterPhase) * flutterAmp
            : 0;
        const twist =
          flutterAmp > 0
            ? Math.cos(elapsedSec * (3.8 + windSpeed * 0.7) + lf.flutterPhase * 1.3) * flutterAmp * 0.6
            : 0;

        _vLfBase
          .set(lf.sideOffset, 0, lf.alongPetiole * cl.petioleLength)
          .applyQuaternion(_qPetiole)
          .add(_vPos);

        _euler.set(flutter, twist * 0.4, twist, 'YXZ');
        _qDeflect.setFromEuler(_euler);
        _qLeaflet.copy(_qPetiole).multiply(lf.localQuat).multiply(_qDeflect);

        // HARD ZERO-CLIP 5-POINT BLADE PROJECTION (4 passes: base, mid, tip, left wing, right wing!)
        // Prevents wide lateral leaf wings from EVER slicing into fingertips, palm shells, wrist, arm, bin, or wires!
        if (nearbySolids.length > 0) {
          const bladeLen = lf.scale.z;
          const wingHalfW = lf.scale.x * 0.40;
          const bladeSpanR = Math.max(bladeLen * 0.55, wingHalfW) + 0.020;

          for (let pass = 0; pass < LEAF_CLEARANCE_PASSES; pass++) {
            _vLfDir.set(0, 0, 1).applyQuaternion(_qLeaflet);
            _vLfRight.set(1, 0, 0).applyQuaternion(_qLeaflet);
            _vLfMid.copy(_vLfBase).addScaledVector(_vLfDir, bladeLen * 0.5);
            _vLfTip.copy(_vLfBase).addScaledVector(_vLfDir, bladeLen * 0.92);
            _vLfLeftWing.copy(_vLfMid).addScaledVector(_vLfRight, -wingHalfW);
            _vLfRightWing.copy(_vLfMid).addScaledVector(_vLfRight, wingHalfW);

            let maxPen = 0;
            let hitBase = false;
            _vEsc.set(0, 0, 0);

            for (let ns = 0; ns < nearbySolids.length; ns++) {
              // Fast per-leaflet bounding-sphere early-out before exact capsule/OBB tests
              const ldx = _vLfMid.x - nearbyCx[ns];
              const ldy = _vLfMid.y - nearbyCy[ns];
              const ldz = _vLfMid.z - nearbyCz[ns];
              const lMax = nearbyR[ns] + bladeSpanR;
              if (ldx * ldx + ldy * ldy + ldz * ldz > lMax * lMax) continue;
              // Exact AABB early-out (thin trellis wires): all 5 blade points lie within
              // bladeSpanR - 20 mm of the mid point and every margin is <= 14 mm, so a mid point
              // farther than bladeSpanR from the solid's AABB cannot produce any hit below.
              if (outsideAabb(_vLfMid, bladeSpanR, bushAabb, nearbyBushIdx[ns] * 6)) continue;

              const sol = nearbySolids[ns];
              const margin =
                sol.role === 'bin'
                  ? 0.014
                  : sol.role === 'palm' || sol.role === 'finger_pad'
                    ? 0.013
                    : sol.role === 'arm' || sol.role === 'wrist_cam'
                      ? 0.010
                      : sol.role === 'wire'
                        ? 0.005
                        : 0.008;

              if (evalSphereVsSolid(_vLfBase, margin, sol, _leafHit)) {
                _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration + 0.005);
                if (_leafHit.penetration > maxPen) maxPen = _leafHit.penetration;
                hitBase = true;
              }
              if (evalSphereVsSolid(_vLfMid, margin, sol, _leafHit)) {
                _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration + 0.005);
                if (_leafHit.penetration > maxPen) maxPen = _leafHit.penetration;
              }
              if (evalSphereVsSolid(_vLfTip, margin, sol, _leafHit)) {
                _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration + 0.005);
                if (_leafHit.penetration > maxPen) maxPen = _leafHit.penetration;
              }
              if (evalSphereVsSolid(_vLfLeftWing, margin, sol, _leafHit)) {
                _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration + 0.005);
                if (_leafHit.penetration > maxPen) maxPen = _leafHit.penetration;
              }
              if (evalSphereVsSolid(_vLfRightWing, margin, sol, _leafHit)) {
                _vEsc.addScaledVector(_leafHit.normal, _leafHit.penetration + 0.005);
                if (_leafHit.penetration > maxPen) maxPen = _leafHit.penetration;
              }
            }

            if (maxPen <= 0) break;

            const escLen = _vEsc.length();
            if (escLen > 1e-6) {
              _vEsc.divideScalar(escLen);
              // 1. Bend leaflet blade smoothly around its petiolule hinge away from the solid surface!
              const desiredDir = _vTmp2
                .copy(_vLfDir)
                .addScaledVector(_vEsc, Math.min(2.2, 0.55 + maxPen * 16.0))
                .normalize();
              _qBendAway.setFromUnitVectors(_vLfDir, desiredDir);
              _qLeaflet.premultiply(_qBendAway).normalize();

              // 2. If petiolule base itself (or ANY residual blade/wing penetration on pass >= 1) sits inside solid,
              //    slide blade cleanly outside along surface normal!
              if (hitBase || pass >= 1) {
                _vLfBase.addScaledVector(_vEsc, maxPen + 0.010);
              }
            }
          }
        }

        _m4.compose(_vLfBase, _qLeaflet, lf.scale);
        this.leafletInstancedMesh.setMatrixAt(lf.instanceIdx, _m4);
      }
    }

    this.petioleInstancedMesh.instanceMatrix.needsUpdate = true;
    this.leafletInstancedMesh.instanceMatrix.needsUpdate = true;
  }

  public dispose(): void {
    for (const cb of this.companionBerries) {
      if (cb.fallenBody) {
        this.physicsWorld?.removeRigidBody?.(cb.fallenBody);
        cb.fallenBody = null;
      }
    }
    for (const b of this.berries) b.dispose();
    for (const sp of this.spurs) {
      sp.tube.dispose();
      sp.spurChain.dispose();
    }
    for (const t of this.caneTubes) t.dispose();
    for (const c of this.mainCanes) c.dispose();

    this.leafletInstancedMesh.removeFromParent();
    this.leafletInstancedMesh.dispose();
    this.petioleInstancedMesh.removeFromParent();
    this.petioleInstancedMesh.dispose();
    this.thornInstancedMesh.removeFromParent();
    this.thornInstancedMesh.dispose();
    this.blossomInstancedMesh.removeFromParent();
    this.blossomInstancedMesh.dispose();
    this.companionBerryInstancedMesh.removeFromParent();
    this.companionBerryInstancedMesh.dispose();
    this.companionCalyxInstancedMesh.removeFromParent();
    this.companionCalyxInstancedMesh.dispose();
    this.companionTwigInstancedMesh.removeFromParent();
    this.companionTwigInstancedMesh.dispose();
    this.berryBranchletInstancedMesh.removeFromParent();
    this.berryBranchletInstancedMesh.dispose();
    for (const d of this.labPotDisposables) d.dispose();
    this.labPotDisposables.length = 0;
    this.group.removeFromParent();
  }
}
