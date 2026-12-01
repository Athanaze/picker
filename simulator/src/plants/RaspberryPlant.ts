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

/** Lightweight visual companion berry/bud mounted on flexing fruiting panicles for lush 4-8 fruit clusters! */
interface CompanionClusterBerry {
  spurChain: ElasticCaneChain;
  attachT: number;
  branchOffset: THREE.Vector3;
  droopQuat: THREE.Quaternion;
  scale: number;
  calyxScale: number;
  berryInstanceIdx: number;
  calyxInstanceIdx: number;
  twigInstanceIdx: number;
  /** World offset a robot part pushed this (visual-only) cluster berry by on its twig; springs back when free */
  pushOffset: THREE.Vector3;
  /** Knocked off by the robot (pushed past its twig bend): falls as a Rapier ball, calyx + twig stay on the spur */
  fallenBody: RAPIER.RigidBody | null;
}

/** Max twig bend a robot part can push a visual cluster berry before it is knocked off its receptacle (m) */
const COMPANION_MAX_PUSH_M = 0.045;
const COMPANION_BERRY_MASS_KG = 0.004;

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
  }>;
}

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
const _vCompBase = new THREE.Vector3();
const _vNearBerry = new THREE.Vector3();
const _qCompFall = new THREE.Quaternion();

function isRobotRole(role: SolidCollisionPrimitive['role']): boolean {
  return role === 'finger_pad' || role === 'palm' || role === 'wrist_cam' || role === 'arm';
}

/** Collects the robot solids into `_robotSolids` and their union AABB into `_robotAabb`; false if there are none */
function collectRobotSolids(solidObstacles: readonly SolidCollisionPrimitive[]): boolean {
  _robotSolids.length = 0;
  _robotAabb[0] = _robotAabb[1] = _robotAabb[2] = Infinity;
  _robotAabb[3] = _robotAabb[4] = _robotAabb[5] = -Infinity;
  for (let i = 0; i < solidObstacles.length; i++) {
    const sol = solidObstacles[i];
    if (!isRobotRole(sol.role)) continue;
    _robotSolids.push(sol);
    writeSolidAabb(sol, _robotSolAabbTmp, 0);
    for (let k = 0; k < 3; k++) {
      if (_robotSolAabbTmp[k] < _robotAabb[k]) _robotAabb[k] = _robotSolAabbTmp[k];
      if (_robotSolAabbTmp[k + 3] > _robotAabb[k + 3]) _robotAabb[k + 3] = _robotSolAabbTmp[k + 3];
    }
  }
  return _robotSolids.length > 0;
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
      Omit<CompanionClusterBerry, 'berryInstanceIdx' | 'calyxInstanceIdx' | 'twigInstanceIdx' | 'pushOffset' | 'fallenBody'> & {
        colorHex: number;
      }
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
            if (roll < 0.36) {
              colorHex = rng() < 0.5 ? 0x6e8c52 : 0x889e68;
              cScale = 0.62 + rng() * 0.22;
              calyxScale = 1.28;
            } else if (roll < 0.64) {
              colorHex = rng() < 0.5 ? 0xe49472 : 0xdc7660;
              cScale = 0.82 + rng() * 0.16;
              calyxScale = 1.12;
            } else {
              colorHex = rng() < 0.5 ? 0xd40630 : 0xa80326;
              cScale = 0.92 + rng() * 0.16;
              calyxScale = 1.05;
            }

            companionDrafts.push({
              spurChain,
              attachT: cAttachT,
              branchOffset,
              droopQuat: new THREE.Quaternion().setFromEuler(
                new THREE.Euler((rng() - 0.5) * 0.45, rng() * Math.PI * 2, (rng() - 0.5) * 0.45),
              ),
              scale: cScale,
              calyxScale,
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
              spurChain,
              attachT: cAttachT,
              branchOffset,
              droopQuat: new THREE.Quaternion().setFromEuler(
                new THREE.Euler((rng() - 0.5) * 0.38, rng() * Math.PI * 2, (rng() - 0.5) * 0.38),
              ),
              scale: cScale,
              calyxScale,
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
      this.companionBerries.push({
        spurChain: cd.spurChain,
        attachT: cd.attachT,
        branchOffset: cd.branchOffset,
        droopQuat: cd.droopQuat,
        scale: cd.scale,
        calyxScale: cd.calyxScale,
        berryInstanceIdx: i,
        calyxInstanceIdx: i,
        twigInstanceIdx: i,
        pushOffset: new THREE.Vector3(),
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
        _vTmp2.copy(_upVec).applyQuaternion(_qBase);
        _qLeaflet.setFromUnitVectors(
          _downVec,
          _vTmp1.set(0, -1, 0).addScaledVector(_vTmp2, 0.22).normalize(),
        );
        _qLeaflet.multiply(br.droopQuat);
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

        _vTmp2.copy(_upVec).applyQuaternion(_qBase);
        _qLeaflet.setFromUnitVectors(
          _downVec,
          _vTmp1.set(0, -1, 0).addScaledVector(_vTmp2, 0.22).normalize(),
        );
        _qLeaflet.multiply(br.droopQuat);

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

    const compRelax = Math.exp(-safeDt * 5.0);
    const robotNearAny =
      robotNear || (instantPart && solidObstacles !== undefined && solidObstacles.length > 0 && collectRobotSolids(solidObstacles));
    for (let i = 0; i < this.companionBerries.length; i++) {
      const cb = this.companionBerries[i];
      cb.spurChain.sampleAt(cb.attachT, _vPos, _qBase);
      _vTmp1.copy(cb.branchOffset).applyQuaternion(_qBase);
      _vPos2.copy(_vPos).add(_vTmp1);

      _vTmp2.copy(_upVec).applyQuaternion(_qBase);
      _qLeaflet.setFromUnitVectors(
        _downVec,
        _vTmp3.set(0, -1, 0).addScaledVector(_vTmp2, 0.2).normalize(),
      );
      _qLeaflet.multiply(cb.droopQuat);

      // Visual-only cluster berries still never pass through the robot: a pressing part pushes the berry aside on
      // its twig (springs back once free). Pushed past COMPANION_MAX_PUSH_M it is knocked off its receptacle and
      // falls under Rapier gravity (calyx + twig stay on the spur). Replay frames (instantPart) project from rest.
      let fallen = cb.fallenBody;
      if (!fallen) {
        if (instantPart) {
          cb.pushOffset.set(0, 0, 0);
        } else if (cb.pushOffset.lengthSq() > 1e-12) {
          cb.pushOffset.multiplyScalar(compRelax);
          if (cb.pushOffset.lengthSq() < 1e-10) cb.pushOffset.set(0, 0, 0);
        }
        if (robotNearAny) {
          const rc = 0.0100 * cb.scale;
          _vCompBase.set(0, -0.0092 * cb.scale, 0).applyQuaternion(_qLeaflet).add(_vPos2);
          _vCompBody.copy(_vCompBase).add(cb.pushOffset);
          if (nearRobotAabb(_vCompBody, rc + 0.002)) {
            for (let pass = 0; pass < 6; pass++) {
              let hit = false;
              for (let s = 0; s < _robotSolids.length; s++) {
                if (evalSphereVsSolid(_vCompBody, rc + 0.0005, _robotSolids[s], _leafHit) && _leafHit.penetration > 1e-5) {
                  _vCompBody.addScaledVector(_leafHit.normal, _leafHit.penetration);
                  hit = true;
                }
              }
              if (!hit) break;
            }
            cb.pushOffset.copy(_vCompBody).sub(_vCompBase);
            if (cb.pushOffset.length() > COMPANION_MAX_PUSH_M) {
              if (!instantPart && this.physicsWorld?.ready) {
                fallen = this.knockOffCompanion(cb, _vCompBody, _qLeaflet);
              } else {
                cb.pushOffset.clampLength(0, COMPANION_MAX_PUSH_M * 1.5);
              }
            }
          }
        }
        if (!fallen && cb.pushOffset.lengthSq() > 0) {
          _vTmp1.add(cb.pushOffset);
          _vPos2.add(cb.pushOffset);
        }
      }

      const twigLen = _vTmp1.length();
      if (twigLen > 1e-4) {
        _vTmp2.copy(_vTmp1).divideScalar(twigLen);
        _qDeflect.setFromUnitVectors(_zVec, _vTmp2);
        _vScale.set(0.7, 0.7, twigLen);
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
