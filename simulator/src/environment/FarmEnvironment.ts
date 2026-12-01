import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  SCENE_LAYOUT,
  type IPhysicsWorld,
  type SolidCollisionPrimitive,
} from '../types/sim';
import type { EnvironmentTextureBundle } from './EnvironmentTextures';
import type { WindField } from './WindField';

interface SwayingInstanceData {
  basePosition: THREE.Vector3;
  baseRotationY: number;
  baseTiltX: number;
  baseTiltZ: number;
  scale: THREE.Vector3;
  activeScale: THREE.Vector3;
  phase: number;
  stiffness: number;
  densityThreshold: number;
  visible: boolean;
  isLeftAdjacent?: boolean;
}

interface BerryFleckData {
  position: THREE.Vector3;
  scale: THREE.Vector3;
  densityThreshold: number;
}

/** Deterministic PRNG for repeatable farm layout */
/** Galvanized wire-guide staple torus on each hero crossbar end: ring radius / tube radius (m) */
const STAPLE_RING_R_M = 0.008;
const STAPLE_TUBE_R_M = 0.0022;
/**
 * The ring center sits 1 mm below the 38 mm crossbar top (bar half height 0.019 vs ring at +0.018), so the arch spans
 * bar top .. ring center + ring r + tube r: rigid OBB half height and center offset above the ring center (m).
 */
const STAPLE_ARCH_HALF_H_M = (STAPLE_RING_R_M + STAPLE_TUBE_R_M - 0.001) * 0.5;
const STAPLE_ARCH_CENTER_ABOVE_RING_M = 0.001 + STAPLE_ARCH_HALF_H_M;

function createRng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Photorealistic Procedural Raspberry Farm Scene:
 * - Sculpted farm field terrain + distant 360° rolling countryside hills
 * - Worn mowed grass & wheel-track robot walking alley
 * - Furrowed loamy soil raised berry beds crowned with layered golden straw/wood-chip mulch
 * - Authentic cedar T-post raspberry trellis system with crossbars, tensioned galvanized wires & H-braces
 * - Instanced flanking berry rows (leafy bushes, sticks, subtle berry flecks) for 60fps depth & parallax
 * - Instanced ground weeds/clovers/straw tufts & distant orchard windbreak tree line
 * - Clean Rapier3D ground, raised-bed, and trellis-post static colliders
 */
/**
 * Rapier contact skin of the static trellis colliders (posts, crossbars, staples, steel wires; only berries collide
 * with them). Rapier resolves resting contacts ~1.3 mm deep (allowed linear error + prediction), which would sink a
 * resting berry 1.3 mm into the 2.2 mm steel wire; the skin keeps it on the surface (~+0.2 mm).
 */
const TRELLIS_BERRY_CONTACT_SKIN_M = 0.0015;

export class FarmEnvironment {
  public readonly group = new THREE.Group();

  private readonly textures: EnvironmentTextureBundle;
  private readonly physics: IPhysicsWorld | null;
  private physicsRegistered = false;
  private physicsEnabled = true;
  private static readonly EMPTY_COLLIDERS: SolidCollisionPrimitive[] = [];
  private readonly registeredColliders: RAPIER.Collider[] = [];
  private readonly registeredBodies: RAPIER.RigidBody[] = [];
  private readonly solidColliders: SolidCollisionPrimitive[] = [];
  private wasWindMoving = false;

  // Materials affected by rain wetness
  private readonly soilMat: THREE.MeshStandardMaterial;
  private readonly mulchMat: THREE.MeshStandardMaterial;
  private readonly mulchChipMat: THREE.MeshStandardMaterial;
  private readonly laneMat: THREE.MeshStandardMaterial;
  private readonly fieldMat: THREE.MeshStandardMaterial;
  private readonly woodMat: THREE.MeshStandardMaterial;
  private readonly wireMat: THREE.MeshStandardMaterial;
  private readonly flankingFoliageMat: THREE.MeshStandardMaterial;
  private readonly flankingSprayMat: THREE.MeshStandardMaterial;
  private readonly weedMat: THREE.MeshStandardMaterial;
  private readonly disposables: Array<{ dispose: () => void }> = [];

  // Wind-swaying & density-scaled instanced meshes
  private weedMesh: THREE.InstancedMesh | null = null;
  private readonly weedData: SwayingInstanceData[] = [];
  private flankingBushMesh: THREE.InstancedMesh | null = null;
  private readonly flankingBushData: SwayingInstanceData[] = [];
  private flankingSprayMesh: THREE.InstancedMesh | null = null;
  private readonly flankingSprayData: SwayingInstanceData[] = [];
  private flankingFleckMesh: THREE.InstancedMesh | null = null;
  private readonly flankingFleckData: BerryFleckData[] = [];
  private plantationDensity = 1.45;
  private readonly zeroScale = new THREE.Vector3(0, 0, 0);
  private readonly tmpScale = new THREE.Vector3();

  // Reusable scratch objects for zero-GC animation updates
  private readonly tmpMatrix = new THREE.Matrix4();
  private readonly tmpQuat = new THREE.Quaternion();
  private readonly tmpEuler = new THREE.Euler();
  private readonly tmpWind = new THREE.Vector3();

  // Base dry colors for wetness darkening interpolation
  private readonly drySoilColor = new THREE.Color('#d8c6b2');
  private readonly wetSoilColor = new THREE.Color('#796554');
  private readonly dryMulchColor = new THREE.Color('#f2e3cc');
  private readonly wetMulchColor = new THREE.Color('#a48a68');
  private readonly dryLaneColor = new THREE.Color('#e8e6d6');
  private readonly wetLaneColor = new THREE.Color('#9fa38d');
  private readonly dryWoodColor = new THREE.Color('#ded4c6');
  private readonly wetWoodColor = new THREE.Color('#8c8070');

  private readonly allFlankingRowsX: number[];

  constructor(textures: EnvironmentTextureBundle, physics?: IPhysicsWorld | null) {
    this.group.name = 'FarmEnvironment';
    this.textures = textures;
    this.physics = physics ?? null;

    // Combine declared flanking rows with extended outer rows for lush panoramic depth
    this.allFlankingRowsX = [
      ...SCENE_LAYOUT.flankingRowX,
      -5.02,
      -6.78,
      5.82,
      7.58,
    ];

    // Configure PBR Materials
    this.soilMat = new THREE.MeshStandardMaterial({
      color: this.drySoilColor.clone(),
      map: this.configureRepeat(textures.soil.map, 2.2, 22),
      normalMap: this.configureRepeat(textures.soil.normalMap, 2.2, 22),
      normalScale: new THREE.Vector2(1.25, 1.25),
      roughnessMap: this.configureRepeat(textures.soil.roughnessMap, 2.2, 22),
      aoMap: textures.soil.aoMap
        ? this.configureRepeat(textures.soil.aoMap, 2.2, 22)
        : undefined,
      roughness: 0.92,
      metalness: 0.02,
      vertexColors: true,
    });

    this.mulchMat = new THREE.MeshStandardMaterial({
      color: this.dryMulchColor.clone(),
      map: this.configureRepeat(textures.mulch.map, 1.3, 24),
      normalMap: this.configureRepeat(textures.mulch.normalMap, 1.3, 24),
      normalScale: new THREE.Vector2(1.15, 1.15),
      roughnessMap: this.configureRepeat(textures.mulch.roughnessMap, 1.3, 24),
      roughness: 0.88,
      metalness: 0.02,
    });

    this.mulchChipMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      roughness: 0.92,
      metalness: 0.0,
      envMapIntensity: 0.45,
    });

    this.laneMat = new THREE.MeshStandardMaterial({
      color: this.dryLaneColor.clone(),
      map: this.configureRepeat(textures.laneTrack.map, 1, 18),
      normalMap: this.configureRepeat(textures.laneTrack.normalMap, 1, 18),
      normalScale: new THREE.Vector2(1.05, 1.05),
      roughnessMap: this.configureRepeat(textures.laneTrack.roughnessMap, 1, 18),
      roughness: 0.92,
      metalness: 0.01,
      vertexColors: true,
    });

    this.fieldMat = new THREE.MeshStandardMaterial({
      color: 0xe2e6d0,
      map: this.configureRepeat(textures.fieldGrass.map, 46, 46),
      normalMap: this.configureRepeat(textures.fieldGrass.normalMap, 46, 46),
      normalScale: new THREE.Vector2(0.75, 0.75),
      roughnessMap: this.configureRepeat(textures.fieldGrass.roughnessMap, 46, 46),
      roughness: 0.92,
      metalness: 0.0,
      envMapIntensity: 0.62,
      vertexColors: true,
    });

    this.woodMat = new THREE.MeshStandardMaterial({
      color: this.dryWoodColor.clone(),
      map: this.configureRepeat(textures.trellisWood.map, 1, 2.4),
      normalMap: this.configureRepeat(textures.trellisWood.normalMap, 1, 2.4),
      normalScale: new THREE.Vector2(1.1, 1.1),
      roughnessMap: this.configureRepeat(textures.trellisWood.roughnessMap, 1, 2.4),
      roughness: 0.86,
      metalness: 0.03,
      vertexColors: true,
    });

    this.wireMat = new THREE.MeshStandardMaterial({
      color: 0xc8d0d6,
      map: this.configureRepeat(textures.galvanizedWire.map, 1, 40),
      normalMap: this.configureRepeat(textures.galvanizedWire.normalMap, 1, 40),
      roughnessMap: this.configureRepeat(textures.galvanizedWire.roughnessMap, 1, 40),
      roughness: 0.36,
      metalness: 0.82,
    });

    this.flankingFoliageMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: this.configureRepeat(textures.distantFoliage.map, 4.8, 4.8),
      normalMap: this.configureRepeat(textures.distantFoliage.normalMap, 4.8, 4.8),
      normalScale: new THREE.Vector2(0.45, 0.45),
      roughnessMap: this.configureRepeat(textures.distantFoliage.roughnessMap, 4.8, 4.8),
      roughness: 0.88,
      metalness: 0.0,
      envMapIntensity: 0.30,
    });

    this.flankingSprayMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: textures.flankingLeafSprayMap,
      normalMap: textures.flankingLeafSprayNormal,
      normalScale: new THREE.Vector2(0.65, 0.65),
      alphaTest: 0.42,
      side: THREE.DoubleSide,
      roughness: 0.78,
      metalness: 0.0,
      envMapIntensity: 0.34,
    });

    this.weedMat = new THREE.MeshStandardMaterial({
      color: 0xe6eed4,
      map: textures.weedTuftMap,
      alphaTest: 0.42,
      side: THREE.DoubleSide,
      roughness: 0.82,
      metalness: 0.0,
      envMapIntensity: 0.38,
    });

    this.disposables.push(
      this.soilMat,
      this.mulchMat,
      this.mulchChipMat,
      this.laneMat,
      this.fieldMat,
      this.woodMat,
      this.wireMat,
      this.flankingFoliageMat,
      this.flankingSprayMat,
      this.weedMat,
    );

    // Build all photorealistic farm components
    this.buildTerrainAndRollingHills();
    this.buildRobotWalkingLane();
    this.buildRaisedBerryBeds();
    this.buildHeroRowTrellis();
    this.buildFlankingRowsTrellisAndBushes();
    this.buildHeroBedMicroDetail();
    this.buildGroundWeeds();
    this.buildDistantTreeLineAndFence();

    // Apply initial plantation density across flanking hedgerows, berry clusters & ground foliage
    this.setPlantationDensity(this.plantationDensity);

    // Register Rapier3D physics colliders if physics world is already initialized
    this.tryRegisterPhysics();
  }

  private configureRepeat(
    tex: THREE.CanvasTexture,
    rx: number,
    ry: number,
  ): THREE.CanvasTexture {
    tex.repeat.set(rx, ry);
    tex.needsUpdate = true;
    return tex;
  }

  /** Analytical ground height outside the flat farm core for seamless distant hills */
  public getTerrainElevation(x: number, z: number): number {
    const r = Math.hypot(x, z);
    if (r <= 16.5) return 0;
    const t = THREE.MathUtils.smoothstep(r, 16.5, 52.0);
    const hill1 = Math.sin(x * 0.048 + 0.7) * Math.cos(z * 0.044 - 0.5) * 4.4;
    const hill2 = Math.sin(x * 0.092 - z * 0.072 + 1.9) * 2.0;
    const ridge = Math.max(0, (r - 20.0) * 0.085);
    return t * (Math.max(0, hill1 + hill2 + 2.8) + ridge);
  }

  /** 1. Expansive farm ground + rolling 360° hills kept cleanly inside camera far=120m */
  private buildTerrainAndRollingHills(): void {
    const size = 184;
    const segs = 104;
    const geo = new THREE.PlaneGeometry(size, size, segs, segs);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position as THREE.BufferAttribute;
    const colors = new Float32Array(pos.count * 3);
    const col = new THREE.Color();

    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const h = this.getTerrainElevation(x, z);
      // Slight -0.006m recessed floor across berry plot so opaque walking lanes at y=0 have zero z-fighting
      const plotMask =
        (1.0 - THREE.MathUtils.smoothstep(Math.abs(x), 8.5, 11.5)) *
        (1.0 - THREE.MathUtils.smoothstep(Math.abs(z), 10.5, 13.0));
      pos.setY(i, h - plotMask * 0.006);

      const r = Math.hypot(x, z);
      // Rich earthy olive meadow near rows transitioning to warm woodland hillside tones
      const hillBlend = THREE.MathUtils.smoothstep(r, 16, 78);
      const patch = 0.5 + 0.5 * Math.sin(x * 0.17 + z * 0.13) * Math.cos(x * 0.09 - z * 0.19);
      col.setRGB(
        THREE.MathUtils.lerp(0.84, 0.58, hillBlend) + (patch - 0.5) * 0.08,
        THREE.MathUtils.lerp(0.88, 0.67, hillBlend) + (patch - 0.5) * 0.07,
        THREE.MathUtils.lerp(0.76, 0.54, hillBlend),
      );
      colors[i * 3] = col.r;
      colors[i * 3 + 1] = col.g;
      colors[i * 3 + 2] = col.b;
    }

    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();

    const mesh = new THREE.Mesh(geo, this.fieldMat);
    mesh.name = 'FarmGroundAndHills';
    mesh.receiveShadow = true;
    this.group.add(mesh);
    this.disposables.push(geo);

    // Rigid Orchard ground half-space box (top surface EXACTLY at y = 0.0, 1.0 m thick to prevent fast-step tunneling)
    this.solidColliders.push({
      id: 'orchard_ground_plane',
      kind: 'box',
      role: 'ground',
      rigid: true,
      center: [0, -0.5, 0],
      halfExtents: [60.0, 0.5, 60.0],
      quat: [0, 0, 0, 1],
    });
  }

  /** 2. Mowed/dirt wheel-track robot walking alley centered on robot path x = 0 */
  private buildRobotWalkingLane(): void {
    const width = 1.18;
    const length = 22.0;
    const geo = new THREE.PlaneGeometry(width, length, 24, 48);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position as THREE.BufferAttribute;
    const colors = new Float32Array(pos.count * 3);

    for (let i = 0; i < pos.count; i++) {
      const lx = pos.getX(i); // [-width/2 .. +width/2], centered at x = 0
      const lz = pos.getZ(i);
      const edgeProx = Math.abs(lx) / (width * 0.5);
      const endProx = Math.abs(lz) / (length * 0.5);

      // Keep central walking surface completely flat at y = 0.0; gently tuck outer edges below field grass
      const edgeDrop = THREE.MathUtils.smoothstep(edgeProx, 0.84, 1.0) * 0.008;
      const endDrop = THREE.MathUtils.smoothstep(endProx, 0.92, 1.0) * 0.008;
      pos.setY(i, -Math.max(edgeDrop, endDrop));

      // Slight darkening near bed edges for natural contact AO
      const shade = THREE.MathUtils.lerp(1.0, 0.84, THREE.MathUtils.smoothstep(edgeProx, 0.65, 1.0));
      const endFade = 1.0 - THREE.MathUtils.smoothstep(Math.abs(lz), 9.2, 11.0) * 0.12;
      colors[i * 3] = shade * endFade;
      colors[i * 3 + 1] = shade * endFade;
      colors[i * 3 + 2] = shade * endFade;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();

    // Place lane cleanly at y = 0.0 centered along robot walking path x = 0
    const laneMesh = new THREE.Mesh(geo, this.laneMat);
    laneMesh.name = 'RobotWalkingLane';
    laneMesh.position.set(0.0, 0.0, 0.0);
    laneMesh.receiveShadow = true;
    this.group.add(laneMesh);
    this.disposables.push(geo);

    // Also add worn neighbor alleyways between flanking rows for visual continuity
    const extraAlleyXs = [1.41, -2.36, 3.16];
    for (const ax of extraAlleyXs) {
      const m = new THREE.Mesh(geo, this.laneMat);
      m.position.set(ax, 0.0, 0.0);
      m.receiveShadow = true;
      this.group.add(m);
    }
  }

  /** Build a custom sculpted raised-bed geometry (furrowed soil base + golden mulch blanket) */
  private createRaisedBedGeometry(
    halfWidth: number,
    height: number,
    halfLength: number,
    isMulchCrown: boolean,
  ): THREE.BufferGeometry {
    const segsX = isMulchCrown ? 10 : 14;
    const segsZ = 48;
    const geo = new THREE.PlaneGeometry(halfWidth * 2, halfLength * 2, segsX, segsZ);
    geo.rotateX(-Math.PI / 2);

    const pos = geo.attributes.position as THREE.BufferAttribute;
    const uv = geo.attributes.uv as THREE.BufferAttribute;
    const colors = new Float32Array(pos.count * 3);

    for (let i = 0; i < pos.count; i++) {
      const lx = pos.getX(i);
      const lz = pos.getZ(i);
      const nx = Math.abs(lx) / halfWidth; // 0 at center, 1 at outer shoulder
      const nz = Math.abs(lz) / halfLength;

      // Smooth flat-topped agricultural raised-bed profile (cosine shoulders)
      const endTaper = 1.0 - THREE.MathUtils.smoothstep(nz, 0.94, 1.0);
      let yProfile: number;
      if (isMulchCrown) {
        // Mulch blanket drapes nicely across the crown & upper shoulders
        const edgeWave = Math.sin(lz * 2.9 + (lx > 0 ? 1.1 : -0.7)) * 0.06;
        const nClamped = THREE.MathUtils.clamp(nx + edgeWave, 0, 1);
        yProfile = Math.cos(Math.min(1, nClamped * 1.05) * Math.PI * 0.5);
        yProfile = Math.pow(Math.max(0, yProfile), 0.55);
      } else {
        // Soil berm rises cleanly to flat crown for bush roots
        const shoulder = THREE.MathUtils.smoothstep(nx, 0.42, 1.0);
        yProfile = 1.0 - shoulder * shoulder * (3 - 2 * shoulder);
      }

      // Organic micro-undulation along soil clods & mulch
      const micro =
        (Math.sin(lz * 3.7 + lx * 11.2) * 0.0035 + Math.cos(lz * 7.3 - lx * 8.1) * 0.0025) *
        yProfile;

      const baseY = isMulchCrown ? -0.004 : -0.015;
      const topH = isMulchCrown ? height + 0.006 : height;
      const y = baseY + (topH - baseY) * yProfile * endTaper + micro;
      pos.setY(i, y);

      // Ambient occlusion darkening along the soil trench base
      const ao = THREE.MathUtils.lerp(0.68, 1.0, THREE.MathUtils.smoothstep(yProfile, 0.0, 0.55));
      colors[i * 3] = ao;
      colors[i * 3 + 1] = ao;
      colors[i * 3 + 2] = ao;

      // Keep UVs proportional to world meters
      uv.setXY(i, (lx / (halfWidth * 2)) + 0.5, (lz + halfLength) / (halfLength * 2));
    }

    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.setAttribute('uv2', uv.clone());
    geo.computeVertexNormals();
    return geo;
  }

  /** 3. Raised mulched soil berry beds for Hero Row + Flanking Rows */
  private buildRaisedBerryBeds(): void {
    const bedHalfW = SCENE_LAYOUT.heroBedWidth * 0.5 + 0.06; // 0.29m half-width -> clears x = +0.25m cleanly!
    const mulchHalfW = SCENE_LAYOUT.heroBedWidth * 0.5 - 0.02; // 0.21m crown blanket
    const bedH = SCENE_LAYOUT.heroBedHeight; // 0.08m
    const halfLen = SCENE_LAYOUT.rowHalfLength + 0.45;

    const soilGeo = this.createRaisedBedGeometry(bedHalfW, bedH, halfLen, false);
    const mulchGeo = this.createRaisedBedGeometry(mulchHalfW, bedH, halfLen - 0.15, true);
    this.disposables.push(soilGeo, mulchGeo);

    const allRowXs = [SCENE_LAYOUT.heroRowX, ...this.allFlankingRowsX];
    for (const rx of allRowXs) {
      const soilMesh = new THREE.Mesh(soilGeo, this.soilMat);
      soilMesh.position.set(rx, 0, 0);
      soilMesh.receiveShadow = true;
      soilMesh.castShadow = rx === SCENE_LAYOUT.heroRowX;
      this.group.add(soilMesh);

      const mulchMesh = new THREE.Mesh(mulchGeo, this.mulchMat);
      mulchMesh.position.set(rx, 0, 0);
      mulchMesh.receiveShadow = true;
      this.group.add(mulchMesh);
    }

    // Rigid boxes for hero & adjacent raised soil/mulch berry beds (top flush with visible mulch crown at y = 0.084 m)
    const rigidBedHalfW = SCENE_LAYOUT.heroBedWidth * 0.5;
    const rigidBedHalfH = (bedH + 0.004) * 0.5;
    const rigidBedHalfLen = SCENE_LAYOUT.rowHalfLength + 0.3;
    const rigidBedRows: Array<{ id: string; x: number }> = [
      { id: 'orchard_raised_bed_hero', x: SCENE_LAYOUT.heroRowX },
      { id: 'orchard_raised_bed_left', x: -1.48 },
      { id: 'orchard_raised_bed_right', x: 2.28 },
    ];
    for (const bed of rigidBedRows) {
      this.solidColliders.push({
        id: bed.id,
        kind: 'box',
        role: 'ground',
        rigid: true,
        center: [bed.x, rigidBedHalfH, 0],
        halfExtents: [rigidBedHalfW, rigidBedHalfH, rigidBedHalfLen],
        quat: [0, 0, 0, 1],
      });
    }
  }

  /** Create a weathered wooden timber post geometry with vertex-colored mossy dark base */
  private createWeatheredPostGeometry(radiusBottom: number, radiusTop: number, height: number): THREE.BufferGeometry {
    const geo = new THREE.CylinderGeometry(radiusTop, radiusBottom, height, 10, 6);
    geo.translate(0, height * 0.5, 0);

    const pos = geo.attributes.position as THREE.BufferAttribute;
    const colors = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      const y = pos.getY(i);
      const t = y / height;
      // Dark damp mossy base collar near soil entry (y < 0.28m)
      const mossMix = 1.0 - THREE.MathUtils.smoothstep(t, 0.02, 0.24);
      const r = THREE.MathUtils.lerp(1.0, 0.48, mossMix);
      const g = THREE.MathUtils.lerp(1.0, 0.58, mossMix);
      const b = THREE.MathUtils.lerp(1.0, 0.40, mossMix);
      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    return geo;
  }

  /** 4. Detailed hero raspberry row T-trellis (posts, crossbars, steel hardware, tensioned wires, end braces) */
  private buildHeroRowTrellis(): void {
    const rowX = SCENE_LAYOUT.heroRowX;
    const bedY = SCENE_LAYOUT.heroBedHeight;
    const halfLen = SCENE_LAYOUT.rowHalfLength;
    const crossHalfW = SCENE_LAYOUT.trellisCrossbarHalfWidth;
    const wireHeights = SCENE_LAYOUT.trellisWireHeights;

    const trellisGroup = new THREE.Group();
    trellisGroup.name = 'HeroRaspberryTrellis';
    this.group.add(trellisGroup);

    const postHeight = 1.38;
    const postGeo = this.createWeatheredPostGeometry(0.044, 0.039, postHeight);
    const capGeo = new THREE.CylinderGeometry(0.036, 0.041, 0.018, 10);
    const crossbarWidth = (crossHalfW + 0.035) * 2;
    const crossbarGeo = new THREE.BoxGeometry(crossbarWidth, 0.038, 0.042);
    // Add neutral vertex colors so crossbar shares woodMat cleanly
    this.fillVertexColor(crossbarGeo, 0.94, 0.92, 0.89);
    this.fillVertexColor(capGeo, 0.78, 0.75, 0.71);

    const bracketGeo = new THREE.BoxGeometry(0.056, 0.052, 0.054);
    const stapleGeo = new THREE.TorusGeometry(STAPLE_RING_R_M, STAPLE_TUBE_R_M, 6, 10);
    const stapleArchOffset = new THREE.Vector3();
    const metalHardwareMat = new THREE.MeshStandardMaterial({
      color: 0x8f98a0,
      roughness: 0.42,
      metalness: 0.85,
    });

    this.disposables.push(postGeo, capGeo, crossbarGeo, bracketGeo, stapleGeo, metalHardwareMat);

    // Combine exact SCENE_LAYOUT trellisPostZ with outer end posts to span full row length
    const allPostZs = [-halfLen, -7.0, ...SCENE_LAYOUT.trellisPostZ, 7.0, halfLen];
    const heroPostZSet = new Set<number>(SCENE_LAYOUT.trellisPostZ);
    const rng = createRng(5412);
    const postBaseWorld = new THREE.Vector3();
    const postTopWorld = new THREE.Vector3();
    const barWorldPos = new THREE.Vector3();
    const barWorldQuat = new THREE.Quaternion();
    let heroPostIdx = 0;

    for (const pz of allPostZs) {
      const postRoot = new THREE.Group();
      postRoot.position.set(rowX, bedY - 0.04, pz);
      // Subtle realistic rustic tilt on non-hero outer posts; hero posts stay nearly vertical
      const nearHero = Math.abs(pz) < 3.0;
      postRoot.rotation.z = (rng() - 0.5) * (nearHero ? 0.015 : 0.035);
      postRoot.rotation.x = (rng() - 0.5) * (nearHero ? 0.012 : 0.03);
      postRoot.rotation.y = rng() * Math.PI * 2;

      const postMesh = new THREE.Mesh(postGeo, this.woodMat);
      postMesh.castShadow = true;
      postMesh.receiveShadow = true;
      postRoot.add(postMesh);

      const capMesh = new THREE.Mesh(capGeo, this.woodMat);
      capMesh.position.y = postHeight + 0.007;
      capMesh.castShadow = true;
      postRoot.add(capMesh);

      // Keep crossbars aligned cleanly perpendicular to Z axis (undo post random yaw)
      const barHolder = new THREE.Group();
      barHolder.rotation.y = -postRoot.rotation.y;
      postRoot.add(barHolder);

      const barMeshes: THREE.Mesh[] = [];
      const stapleMeshes: THREE.Mesh[] = [];
      for (const wy of wireHeights) {
        const localY = wy - (bedY - 0.04);
        const bar = new THREE.Mesh(crossbarGeo, this.woodMat);
        bar.position.set(0, localY, 0);
        bar.castShadow = true;
        bar.receiveShadow = true;
        barHolder.add(bar);
        barMeshes.push(bar);

        const bracket = new THREE.Mesh(bracketGeo, metalHardwareMat);
        bracket.position.set(0, localY, 0);
        barHolder.add(bracket);

        // Wire guide staples on left & right ends of T-crossbar
        for (const side of [-1, 1]) {
          const staple = new THREE.Mesh(stapleGeo, metalHardwareMat);
          staple.position.set(side * crossHalfW, localY + 0.018, 0);
          staple.rotation.y = Math.PI * 0.5;
          barHolder.add(staple);
          stapleMeshes.push(staple);
        }
      }

      trellisGroup.add(postRoot);

      // Emit exact world-space rigid primitives for all hero-row cedar T-posts & wooden T-crossbars
      if (heroPostZSet.has(pz)) {
        postRoot.updateMatrixWorld(true);
        postBaseWorld.set(0, 0.02, 0).applyMatrix4(postRoot.matrixWorld);
        postTopWorld.set(0, postHeight + 0.014, 0).applyMatrix4(postRoot.matrixWorld);
        this.solidColliders.push({
          id: `trellis_post_${heroPostIdx}`,
          kind: 'capsule',
          role: 'post',
          rigid: true,
          a: [postBaseWorld.x, postBaseWorld.y, postBaseWorld.z],
          b: [postTopWorld.x, postTopWorld.y, postTopWorld.z],
          radius: 0.042,
        });

        for (let wi = 0; wi < barMeshes.length; wi++) {
          barMeshes[wi].getWorldPosition(barWorldPos);
          barMeshes[wi].getWorldQuaternion(barWorldQuat);
          this.solidColliders.push({
            id: `trellis_crossbar_${heroPostIdx}_${wi}`,
            kind: 'box',
            role: 'post',
            rigid: true,
            center: [barWorldPos.x, barWorldPos.y, barWorldPos.z],
            halfExtents: [crossbarWidth * 0.5, 0.019, 0.021],
            quat: [barWorldQuat.x, barWorldQuat.y, barWorldQuat.z, barWorldQuat.w],
          });
        }

        // Rigid galvanized wire-guide staples: the torus arch (r 8 mm, tube 2.2 mm, ring plane along the wire)
        // stands ~9 mm proud of the crossbar top, so fingers must not sink into it. Conservative OBB around the
        // arch above the bar top (bar frame: x = tube thickness, y = arch height, z = arch span along the wire).
        for (let si = 0; si < stapleMeshes.length; si++) {
          const staple = stapleMeshes[si];
          staple.getWorldPosition(barWorldPos);
          staple.parent!.getWorldQuaternion(barWorldQuat);
          stapleArchOffset.set(0, STAPLE_ARCH_CENTER_ABOVE_RING_M, 0).applyQuaternion(barWorldQuat);
          barWorldPos.add(stapleArchOffset);
          this.solidColliders.push({
            id: `trellis_staple_${heroPostIdx}_${si >> 1}_${si & 1 ? 'back' : 'aisle'}`,
            kind: 'box',
            role: 'post',
            rigid: true,
            center: [barWorldPos.x, barWorldPos.y, barWorldPos.z],
            halfExtents: [STAPLE_TUBE_R_M, STAPLE_ARCH_HALF_H_M, STAPLE_RING_R_M + STAPLE_TUBE_R_M],
            quat: [barWorldQuat.x, barWorldQuat.y, barWorldQuat.z, barWorldQuat.w],
          });
        }
        heroPostIdx++;
      }
    }

    // Angled end-post diagonal timber braces at z = -halfLen and z = +halfLen
    const braceGeo = this.createWeatheredPostGeometry(0.032, 0.030, 1.55);
    this.disposables.push(braceGeo);
    for (const sign of [-1, 1]) {
      const brace = new THREE.Mesh(braceGeo, this.woodMat);
      brace.position.set(rowX, bedY - 0.02, sign * (halfLen - 1.05));
      brace.rotation.x = sign * 0.68;
      brace.castShadow = true;
      brace.receiveShadow = true;
      trellisGroup.add(brace);
    }

    // Tensioned galvanized guide wires (twin side wires at each crossbar level + top center guide wire)
    const wireRadius = 0.0022;
    const wireLength = halfLen * 2 + 0.1;
    const wireGeo = new THREE.CylinderGeometry(wireRadius, wireRadius, wireLength, 6, 1);
    wireGeo.rotateX(Math.PI * 0.5);
    this.disposables.push(wireGeo);

    // Rigid steel guide-wire capsules for the robot, 1:1 with each visible wire mesh: same axis, 2.2 mm radius
    // (circumscribes the 6-sided tube) and caps ending flush with the mesh ends. Tensioned galvanized wire does
    // not yield to the hand, so it blocks arm/finger motion like a post (role 'wire' keeps contact reports specific).
    // Robot sweep stays tunnel-free: finger pad r = 10.8 mm + wire r = 2.2 mm = 26 mm combined width vs <= ~9 mm/sub-step.
    const wireCapHalfSpan = wireLength * 0.5 - wireRadius;
    const emitRigidWire = (id: string, wireMesh: THREE.Mesh): void => {
      wireMesh.updateWorldMatrix(true, false);
      postBaseWorld.set(0, 0, -wireCapHalfSpan).applyMatrix4(wireMesh.matrixWorld);
      postTopWorld.set(0, 0, wireCapHalfSpan).applyMatrix4(wireMesh.matrixWorld);
      this.solidColliders.push({
        id,
        kind: 'capsule',
        role: 'wire',
        rigid: true,
        a: [postBaseWorld.x, postBaseWorld.y, postBaseWorld.z],
        b: [postTopWorld.x, postTopWorld.y, postTopWorld.z],
        radius: wireRadius,
      });
    };

    for (let wi = 0; wi < wireHeights.length; wi++) {
      for (const side of [-1, 1]) {
        const wire = new THREE.Mesh(wireGeo, this.wireMat);
        wire.position.set(rowX + side * crossHalfW, wireHeights[wi] + 0.018, 0);
        wire.castShadow = false;
        trellisGroup.add(wire);
        emitRigidWire(`trellis_wire_steel_${wi}_${side < 0 ? 'aisle' : 'back'}`, wire);
      }
    }

    // Top central cane-tie wire at y = 1.28m
    const topWire = new THREE.Mesh(wireGeo, this.wireMat);
    topWire.position.set(rowX, 1.28, 0);
    trellisGroup.add(topWire);
    emitRigidWire('trellis_wire_steel_top', topWire);

    // Non-rigid hero-zone wire proxies for the PLANTS only (8 mm: leaves/canes part smoothly over the wires and
    // rest-overlapping canes stay exempt, see CanePhysics). They enclose the rigid steel capsules above; the robot
    // never sees them (RigidColliderPool skips rigid === false).
    const zMin = -3.8;
    const zMax = 3.8;
    for (let wi = 0; wi < wireHeights.length; wi++) {
      const wy = wireHeights[wi] + 0.018;
      for (const side of [-1, 1]) {
        const wx = rowX + side * crossHalfW;
        this.solidColliders.push({
          id: `trellis_wire_${wi}_${side < 0 ? 'aisle' : 'back'}`,
          kind: 'capsule',
          role: 'wire',
          rigid: false,
          a: [wx, wy, zMin],
          b: [wx, wy, zMax],
          radius: 0.008,
        });
      }
    }
    this.solidColliders.push({
      id: 'trellis_wire_top',
      kind: 'capsule',
      role: 'wire',
      rigid: false,
      a: [rowX, 1.28, zMin],
      b: [rowX, 1.28, zMax],
      radius: 0.008,
    });
  }

  /** Build a multi-tuft irregular organic hedgerow geometry so flanking rows look leafy, never spherical */
  private createOrganicBushClusterGeometry(): THREE.BufferGeometry {
    const subParts: THREE.BufferGeometry[] = [];
    const lobes: Array<{ r: number; sx: number; sy: number; sz: number; ox: number; oy: number; oz: number }> = [
      { r: 0.27, sx: 0.86, sy: 1.24, sz: 1.15, ox: 0.0, oy: 0.02, oz: 0.0 },
      { r: 0.21, sx: 0.95, sy: 0.92, sz: 1.08, ox: 0.12, oy: 0.16, oz: 0.14 },
      { r: 0.20, sx: 0.92, sy: 1.05, sz: 0.98, ox: -0.11, oy: -0.08, oz: -0.15 },
      { r: 0.18, sx: 1.02, sy: 0.88, sz: 1.12, ox: -0.09, oy: 0.22, oz: 0.10 },
      { r: 0.17, sx: 0.88, sy: 0.96, sz: 1.04, ox: 0.10, oy: -0.14, oz: -0.08 },
    ];

    for (let li = 0; li < lobes.length; li++) {
      const l = lobes[li];
      const g = new THREE.DodecahedronGeometry(l.r, 1);
      const pos = g.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < pos.count; i++) {
        const vx = pos.getX(i);
        const vy = pos.getY(i);
        const vz = pos.getZ(i);
        const n1 = Math.sin(vx * 14.5 + vy * 11.2 + li * 1.9) * Math.cos(vz * 13.4 - vy * 9.3);
        const n2 = Math.sin(vx * 24.2 - vz * 21.4 + vy * 17.1 + li);
        const jitter = 1.0 + n1 * 0.24 + n2 * 0.11;
        pos.setXYZ(
          i,
          vx * jitter * l.sx + l.ox,
          vy * jitter * l.sy + l.oy,
          vz * jitter * l.sz + l.oz,
        );
      }
      g.computeVertexNormals();
      subParts.push(g);
    }

    const merged = this.mergeSimpleGeometries(subParts);
    for (const p of subParts) p.dispose();
    return merged;
  }

  /** 5. Instanced flanking parallel berry rows (trellis posts, crossbars, wires, lush foliage & berry flecks) */
  private buildFlankingRowsTrellisAndBushes(): void {
    // Only the left-adjacent row (x = -1.48) is within arm reach from the lane edge (laneMinX = -0.78) -> rigid
    const isRigidFlankRow = (rowX: number): boolean => Math.abs(rowX - -1.48) < 0.05;
    const rng = createRng(88421);
    const halfLen = SCENE_LAYOUT.rowHalfLength;
    const bedY = SCENE_LAYOUT.heroBedHeight;
    const postSpacing = 2.55;

    // Collect post positions along all flanking rows
    const postPositions: Array<{ x: number; z: number; rotY: number; leanZ: number }> = [];
    for (const rx of this.allFlankingRowsX) {
      for (let z = -halfLen; z <= halfLen + 0.01; z += postSpacing) {
        postPositions.push({
          x: rx,
          z,
          rotY: rng() * Math.PI * 2,
          leanZ: (rng() - 0.5) * 0.04,
        });
      }
    }

    // Instanced trellis posts
    const postGeo = this.createWeatheredPostGeometry(0.04, 0.036, 1.34);
    const postInst = new THREE.InstancedMesh(postGeo, this.woodMat, postPositions.length);
    postInst.name = 'FlankingTrellisPosts';
    postInst.castShadow = false;
    postInst.receiveShadow = true;

    const barGeo = new THREE.BoxGeometry(0.32, 0.036, 0.038);
    this.fillVertexColor(barGeo, 0.92, 0.9, 0.86);
    const barInst = new THREE.InstancedMesh(barGeo, this.woodMat, postPositions.length * 2);
    barInst.name = 'FlankingTrellisCrossbars';
    barInst.receiveShadow = true;

    const dummy = new THREE.Object3D();
    const flankTopWorld = new THREE.Vector3();
    const flankBarHalfX = barGeo.parameters.width * 0.5;
    const flankBarHalfY = barGeo.parameters.height * 0.5;
    const flankBarHalfZ = barGeo.parameters.depth * 0.5;
    let barIdx = 0;
    let flankingRigidPostIdx = 0;
    for (let i = 0; i < postPositions.length; i++) {
      const p = postPositions[i];
      dummy.position.set(p.x, bedY - 0.04, p.z);
      dummy.rotation.set(0, p.rotY, p.leanZ);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      postInst.setMatrixAt(i, dummy.matrix);

      // Emit rigid capsules for left-adjacent flanking row posts reachable if robot turns toward -X
      const rigidFlankPost = isRigidFlankRow(p.x) && Math.abs(p.z) <= 5.2;
      const flankPostIdx = rigidFlankPost ? flankingRigidPostIdx++ : -1;
      if (rigidFlankPost) {
        const baseY = bedY - 0.04;
        flankTopWorld.set(0, 1.34, 0).applyMatrix4(dummy.matrix);
        this.solidColliders.push({
          id: `flanking_left_post_${flankPostIdx}`,
          kind: 'capsule',
          role: 'post',
          rigid: true,
          a: [p.x, baseY, p.z],
          b: [flankTopWorld.x, flankTopWorld.y, flankTopWorld.z],
          radius: 0.038,
        });
      }

      for (let wi = 0; wi < SCENE_LAYOUT.trellisWireHeights.length; wi++) {
        const wy = SCENE_LAYOUT.trellisWireHeights[wi];
        dummy.position.set(p.x, wy, p.z);
        dummy.rotation.set(0, 0, p.leanZ * 0.5);
        dummy.updateMatrix();
        barInst.setMatrixAt(barIdx++, dummy.matrix);

        // Matching 1:1 rigid crossbar OBB: its inner end sits 12 cm nearer the lane than the post face,
        // so the hand meets the bar (and its wire) before the rigid post behind it
        if (rigidFlankPost) {
          const q = dummy.quaternion;
          this.solidColliders.push({
            id: `flanking_left_crossbar_${flankPostIdx}_${wi}`,
            kind: 'box',
            role: 'post',
            rigid: true,
            center: [p.x, wy, p.z],
            halfExtents: [flankBarHalfX, flankBarHalfY, flankBarHalfZ],
            quat: [q.x, q.y, q.z, q.w],
          });
        }
      }
    }
    postInst.instanceMatrix.needsUpdate = true;
    barInst.instanceMatrix.needsUpdate = true;
    this.group.add(postInst, barInst);
    this.disposables.push(postGeo, barGeo);

    // Subtle galvanized wires on the 4 closest flanking rows
    const flankWireRadius = 0.002;
    const wireGeo = new THREE.CylinderGeometry(flankWireRadius, flankWireRadius, halfLen * 2, 5, 1);
    wireGeo.rotateX(Math.PI * 0.5);
    const wireInst = new THREE.InstancedMesh(
      wireGeo,
      this.wireMat,
      SCENE_LAYOUT.flankingRowX.length * 4,
    );
    // Caps end flush with the visible wire ends (same as the hero-row steel wires)
    const flankWireCapHalfSpan = halfLen - flankWireRadius;
    let wIdx = 0;
    for (const rx of SCENE_LAYOUT.flankingRowX) {
      for (let wi = 0; wi < SCENE_LAYOUT.trellisWireHeights.length; wi++) {
        const wy = SCENE_LAYOUT.trellisWireHeights[wi] + 0.015;
        for (const side of [-1, 1]) {
          const wx = rx + side * SCENE_LAYOUT.trellisCrossbarHalfWidth;
          dummy.position.set(wx, wy, 0);
          dummy.rotation.set(0, 0, 0);
          dummy.scale.set(1, 1, 1);
          dummy.updateMatrix();
          wireInst.setMatrixAt(wIdx++, dummy.matrix);

          // Rigid 1:1 steel wire capsules on the reachable left flanking row (robot can reach it from the lane edge)
          if (isRigidFlankRow(rx)) {
            this.solidColliders.push({
              id: `flanking_left_wire_steel_${wi}_${side > 0 ? 'aisle' : 'back'}`,
              kind: 'capsule',
              role: 'wire',
              rigid: true,
              a: [wx, wy, -flankWireCapHalfSpan],
              b: [wx, wy, flankWireCapHalfSpan],
              radius: flankWireRadius,
            });
          }
        }
      }
    }
    wireInst.instanceMatrix.needsUpdate = true;
    this.group.add(wireInst);
    this.disposables.push(wireGeo);

    // Instanced compact inner hedgerow core + dense airy serrated alpha-cutout leaf sprays (scales smoothly 0.5..2.5×!)
    const bushGeo = this.createOrganicBushClusterGeometry();
    const bushCountEstimate = this.allFlankingRowsX.length * 64;
    const bushInst = new THREE.InstancedMesh(bushGeo, this.flankingFoliageMat, bushCountEstimate);
    bushInst.name = 'FlankingBerryBushes';
    bushInst.castShadow = false;
    bushInst.receiveShadow = true;

    // Natural outward-arching & drooping 5-frond curved canopy sprig (never flat vertical paper blades!)
    const makeDroopingFrond = (w: number, h: number, yaw: number, pitchOut: number, roll: number, ox: number, oy: number, oz: number) => {
      const g = new THREE.PlaneGeometry(w, h, 3, 3);
      const p = g.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < p.count; i++) {
        const vx = p.getX(i);
        const vy = p.getY(i);
        // Natural umbrella cup + slight outward tip droop
        const droop = -0.06 * (vx * vx * 6 + vy * vy * 4);
        p.setZ(i, droop);
      }
      g.rotateX(pitchOut);
      g.rotateZ(roll);
      g.rotateY(yaw);
      g.translate(ox, oy, oz);
      g.computeVertexNormals();
      return g;
    };

    const fParts = [
      makeDroopingFrond(0.46, 0.44, 0.0, 0.44, 0.08, 0.0, 0.06, 0.08),
      makeDroopingFrond(0.44, 0.42, 1.25, 0.52, -0.10, 0.09, 0.02, -0.04),
      makeDroopingFrond(0.44, 0.42, 2.50, 0.48, 0.12, -0.08, 0.04, -0.06),
      makeDroopingFrond(0.42, 0.40, 3.85, 0.55, -0.08, -0.07, -0.04, 0.07),
      makeDroopingFrond(0.40, 0.38, 5.10, 0.36, 0.06, 0.06, 0.12, 0.02),
    ];
    const sprayGeo = this.mergeSimpleGeometries(fParts);
    for (const fp of fParts) fp.dispose();

    const maxSprays = 1650;
    const sprayInst = new THREE.InstancedMesh(sprayGeo, this.flankingSprayMat, maxSprays);
    sprayInst.name = 'FlankingLeafySprays';
    sprayInst.castShadow = false;
    sprayInst.receiveShadow = true;

    // Non-emissive clustered ruby-crimson, wine & peach berry flecks on closest flanking rows (ZERO night glow!)
    const berryFleckGeo = new THREE.SphereGeometry(0.011, 6, 5);
    const berryFleckMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      emissive: 0x000000,
      emissiveIntensity: 0.0,
      roughness: 0.54,
      metalness: 0.0,
      envMapIntensity: 0.12,
    });
    const maxFlecks = 1200;
    const fleckInst = new THREE.InstancedMesh(berryFleckGeo, berryFleckMat, maxFlecks);
    fleckInst.name = 'FlankingBerryFlecks';

    let bIdx = 0;
    let sIdx = 0;
    let fIdx = 0;
    const col = new THREE.Color();

    for (const rx of this.allFlankingRowsX) {
      const isNearRow = Math.abs(rx) < 4.5;
      const isLeftAdjacent = Math.abs(rx - -1.48) < 0.05;
      let stationIdx = 0;
      for (let z = -halfLen + 0.30; z <= halfLen - 0.30; z += 0.34, stationIdx++) {
        if (bIdx >= bushCountEstimate) break;

        // Interleave primary bush cores (always visible at Sparse) with density fill-in cores (close gaps at Lush/Jungle!)
        const coreThreshold =
          stationIdx % 3 === 0
            ? 0.35
            : stationIdx % 3 === 1
              ? 0.78 + rng() * 0.22
              : 1.28 + rng() * 0.65;

        const sx = isLeftAdjacent ? 0.48 + rng() * 0.15 : 0.54 + rng() * 0.24;
        const sy = 0.62 + rng() * 0.36;
        const sz = 0.68 + rng() * 0.34;
        const px = rx + (rng() - 0.5) * (isLeftAdjacent ? 0.08 : 0.14);
        const py = bedY + 0.36 + rng() * 0.28;
        const pz = z + (rng() - 0.5) * 0.14;
        const rotY = rng() * Math.PI * 2;
        const tiltX = (rng() - 0.5) * 0.20;
        const tiltZ = (rng() - 0.5) * 0.20;

        const baseScale = new THREE.Vector3(sx, sy, sz);
        dummy.position.set(px, py, pz);
        dummy.rotation.set(tiltX, rotY, tiltZ);
        dummy.scale.copy(baseScale);
        dummy.updateMatrix();
        bushInst.setMatrixAt(bIdx, dummy.matrix);

        // Deep shaded forest-emerald interior core (#1a4020..#2b5828)
        col.setHSL(
          0.285 + (rng() - 0.5) * 0.035,
          0.34 + rng() * 0.14,
          0.18 + rng() * 0.10,
        );
        bushInst.setColorAt(bIdx, col);

        this.flankingBushData.push({
          basePosition: new THREE.Vector3(px, py, pz),
          baseRotationY: rotY,
          baseTiltX: tiltX,
          baseTiltZ: tiltZ,
          scale: baseScale,
          activeScale: baseScale.clone(),
          phase: rng() * Math.PI * 2,
          stiffness: isNearRow && Math.abs(pz) < 6.5 ? 1.0 : 0.4,
          densityThreshold: coreThreshold,
          visible: true,
          isLeftAdjacent,
        });
        bIdx++;

        // Layer rich drooping multi-leaflet clusters with staggered density thresholds (0.35..2.35)
        const spraysHere = isNearRow ? 4 : 2;
        for (let k = 0; k < spraysHere && sIdx < maxSprays; k++) {
          const sprayThreshold =
            k === 0
              ? stationIdx % 2 === 0
                ? 0.35
                : 0.65 + rng() * 0.25
              : k === 1
                ? 0.85 + rng() * 0.35
                : k === 2
                  ? 1.25 + rng() * 0.45
                  : 1.68 + rng() * 0.65;

          const sideSign = k === 0 || k === 3 ? (rx < 0 ? 1 : -1) : rng() < 0.5 ? -1 : 1;
          const lateralOff = (isLeftAdjacent ? 0.12 : 0.19) * sideSign + (rng() - 0.5) * 0.10;
          const spX = rx + lateralOff;
          // Uneven natural bush height profile rising slightly higher on upper crown sprays at high density
          const heightWave = 0.12 * Math.sin(z * 1.35 + rx * 2.1);
          const tierBoost = k === 2 ? 0.42 : k === 3 ? 0.54 : k === 1 ? 0.24 : 0.12;
          const spY = bedY + 0.32 + tierBoost + rng() * 0.24 + heightWave;
          const spZ = z + (rng() - 0.5) * 0.30;
          const spRotY = rng() * Math.PI * 2;
          const spTiltX = (rng() - 0.5) * 0.45;
          const spTiltZ = (rng() - 0.5) * 0.45;
          const spScale = (isLeftAdjacent ? 0.66 : 0.78) + rng() * 0.42;

          const sVec = new THREE.Vector3(spScale, spScale * (0.85 + rng() * 0.28), spScale);
          dummy.position.set(spX, spY, spZ);
          dummy.rotation.set(spTiltX, spRotY, spTiltZ);
          dummy.scale.copy(sVec);
          dummy.updateMatrix();
          sprayInst.setMatrixAt(sIdx, dummy.matrix);

          // Rich botanical shading: deep emerald lower/inner clusters -> natural sunlit olive-green upper fronds
          const heightTint = THREE.MathUtils.clamp((spY - 0.32) / 0.85, 0, 1);
          col.setHSL(
            THREE.MathUtils.lerp(0.30, 0.25, heightTint) + (rng() - 0.5) * 0.03,
            0.30 + rng() * 0.14,
            THREE.MathUtils.lerp(0.24, 0.52, heightTint) + (rng() - 0.5) * 0.08,
          );
          sprayInst.setColorAt(sIdx, col);

          this.flankingSprayData.push({
            basePosition: new THREE.Vector3(spX, spY, spZ),
            baseRotationY: spRotY,
            baseTiltX: spTiltX,
            baseTiltZ: spTiltZ,
            scale: sVec,
            activeScale: sVec.clone(),
            phase: rng() * Math.PI * 2,
            stiffness: isNearRow && Math.abs(spZ) < 6.2 ? 0.75 + rng() * 0.4 : 0.2,
            densityThreshold: sprayThreshold,
            visible: true,
            isLeftAdjacent,
          });
          sIdx++;
        }

        // Scatter tight hanging miniature berry bunches on aisle-facing sides of nearest flanking rows (zero night glow!)
        if (isNearRow && fIdx < maxFlecks && rng() < 0.62) {
          const facingSide = rx < 0 ? 1 : -1;
          const clusterCx = rx + facingSide * (isLeftAdjacent ? 0.20 + rng() * 0.07 : 0.22 + rng() * 0.10);
          const clusterCy = bedY + 0.42 + rng() * 0.56;
          const clusterCz = z + (rng() - 0.5) * 0.24;
          const clusterBaseThreshold = 0.42 + rng() * 1.45;
          const berriesInCluster = 3 + Math.floor(rng() * 4); // 3..6 tight grape-like background berries

          for (let bi = 0; bi < berriesInCluster && fIdx < maxFlecks; bi++) {
            const bPos = new THREE.Vector3(
              clusterCx + (rng() - 0.5) * 0.045,
              clusterCy - bi * 0.015 + (rng() - 0.5) * 0.028,
              clusterCz + (rng() - 0.5) * 0.048,
            );
            const bs = 0.82 + rng() * 0.36;
            const bScale = new THREE.Vector3(bs, bs * 1.12, bs);
            // First berry in bunch appears earliest, companions thicken the bunch as density rises!
            const bThreshold = bi === 0 ? clusterBaseThreshold * 0.85 : clusterBaseThreshold + bi * 0.18;

            dummy.position.copy(bPos);
            dummy.rotation.set(0, 0, 0);
            dummy.scale.copy(bScale);
            dummy.updateMatrix();
            fleckInst.setMatrixAt(fIdx, dummy.matrix);

            // Authentic ruby-crimson, deep wine, and turning peach-apricot mix (purely lit, zero emissive!)
            const rPick = rng();
            if (rPick < 0.24) {
              col.setHex(0xe2987e);
            } else if (rPick < 0.40) {
              col.setHex(0x9a0b32);
            } else {
              col.setHex(0xd6103e);
            }
            fleckInst.setColorAt(fIdx, col);

            this.flankingFleckData.push({
              position: bPos,
              scale: bScale,
              densityThreshold: bThreshold,
            });
            fIdx++;
          }
        }
      }
    }

    bushInst.count = bIdx;
    bushInst.instanceMatrix.needsUpdate = true;
    if (bushInst.instanceColor) bushInst.instanceColor.needsUpdate = true;
    this.flankingBushMesh = bushInst;

    sprayInst.count = sIdx;
    sprayInst.instanceMatrix.needsUpdate = true;
    if (sprayInst.instanceColor) sprayInst.instanceColor.needsUpdate = true;
    this.flankingSprayMesh = sprayInst;

    fleckInst.count = fIdx;
    fleckInst.instanceMatrix.needsUpdate = true;
    if (fleckInst.instanceColor) fleckInst.instanceColor.needsUpdate = true;
    this.flankingFleckMesh = fleckInst;

    this.group.add(bushInst, sprayInst, fleckInst);
    this.disposables.push(bushGeo, sprayGeo, berryFleckGeo, berryFleckMat);
  }

  /** 6. Macro close-up scattered organic bark chips & soil clods tucked into hero mulch crown */
  private buildHeroBedMicroDetail(): void {
    const rng = createRng(3319);
    // Irregular flattened organic wood-chip / bark flake geometry (never boxy tiles!)
    const chipGeo = new THREE.DodecahedronGeometry(0.011, 0);
    const cPos = chipGeo.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < cPos.count; i++) {
      const vx = cPos.getX(i);
      const vy = cPos.getY(i);
      const vz = cPos.getZ(i);
      const taper = 1.0 + 0.25 * Math.sin(vx * 90.0 + vz * 70.0);
      cPos.setXYZ(i, vx * 1.45 * taper, vy * 0.28, vz * 0.72);
    }
    chipGeo.computeVertexNormals();

    const count = 175;
    const chipInst = new THREE.InstancedMesh(chipGeo, this.mulchChipMat, count);
    chipInst.name = 'HeroMulchChips';
    chipInst.receiveShadow = true;

    const dummy = new THREE.Object3D();
    const col = new THREE.Color();
    for (let i = 0; i < count; i++) {
      const z = (rng() * 2 - 1) * 4.5;
      // Keep chips naturally nestled on the mulched crown & upper shoulders
      const dx = (rng() * 2 - 1) * 0.20;
      const x = SCENE_LAYOUT.heroRowX + dx;
      const shoulderDrop = Math.max(0, (Math.abs(dx) - 0.12) / 0.14);
      const bedSurfaceY = SCENE_LAYOUT.heroBedHeight * (1 - shoulderDrop * shoulderDrop * 0.65);

      dummy.position.set(x, bedSurfaceY + 0.0015, z);
      dummy.rotation.set((rng() - 0.5) * 0.45, rng() * Math.PI * 2, (rng() - 0.5) * 0.45);
      dummy.scale.set(0.55 + rng() * 0.95, 0.7 + rng() * 0.7, 0.55 + rng() * 1.0);
      dummy.updateMatrix();
      chipInst.setMatrixAt(i, dummy.matrix);

      // Dark weathered cedar bark & soil-stained organic mulch hues (linear HSL L: 0.06..0.15)
      col.setHSL(0.075 + rng() * 0.035, 0.38 + rng() * 0.22, 0.06 + rng() * 0.09);
      chipInst.setColorAt(i, col);
    }

    chipInst.instanceMatrix.needsUpdate = true;
    if (chipInst.instanceColor) chipInst.instanceColor.needsUpdate = true;
    this.group.add(chipInst);
    this.disposables.push(chipGeo);
  }

  /** 7. Instanced ground grass, clover & weed tufts tucked along bed shoulders & post bases */
  private buildGroundWeeds(): void {
    const rng = createRng(60291);

    // Crossed two-plane tuft geometry for full 360-degree volume
    const p1 = new THREE.PlaneGeometry(0.18, 0.17);
    p1.translate(0, 0.08, 0);
    const p2 = p1.clone();
    p2.rotateY(Math.PI * 0.5);
    const p3 = p1.clone();
    p3.rotateY(Math.PI * 0.25);

    const tuftGeo = this.mergeSimpleGeometries([p1, p2, p3]);
    p1.dispose();
    p2.dispose();
    p3.dispose();

    const maxTufts = 1050;
    const weedInst = new THREE.InstancedMesh(tuftGeo, this.weedMat, maxTufts);
    weedInst.name = 'GroundWeedCloverTufts';
    weedInst.receiveShadow = true;

    const dummy = new THREE.Object3D();
    const col = new THREE.Color();
    let idx = 0;

    const addTuft = (
      x: number,
      y: number,
      z: number,
      scaleMin: number,
      scaleMax: number,
      heightFactor = 1.0,
      allowCenterMedian = false,
    ) => {
      if (idx >= maxTufts) return;
      // Keep the twin wheel/paw track corridors clear (x ≈ ±0.16), allowing low mowed median tufts at |x| < 0.09
      if (!allowCenterMedian && Math.abs(x) < 0.24 && Math.abs(z) < 8.5) return;

      const s = scaleMin + rng() * (scaleMax - scaleMin);
      const rotY = rng() * Math.PI * 2;
      const tiltX = (rng() - 0.5) * 0.16;
      const tiltZ = (rng() - 0.5) * 0.16;

      dummy.position.set(x, y, z);
      dummy.rotation.set(tiltX, rotY, tiltZ);
      dummy.scale.set(s, s * heightFactor * (0.82 + rng() * 0.38), s);
      dummy.updateMatrix();
      weedInst.setMatrixAt(idx, dummy.matrix);

      // Varied natural meadow-grass, clover, and sun-cured straw tint
      const isWarmStraw = rng() < 0.12;
      if (isWarmStraw) {
        col.setHSL(0.14 + rng() * 0.04, 0.32 + rng() * 0.16, 0.52 + rng() * 0.18);
      } else {
        col.setHSL(0.245 + (rng() - 0.5) * 0.05, 0.32 + rng() * 0.20, 0.42 + rng() * 0.28);
      }
      weedInst.setColorAt(idx, col);

      const wScale = dummy.scale.clone();
      this.weedData.push({
        basePosition: new THREE.Vector3(x, y, z),
        baseRotationY: rotY,
        baseTiltX: tiltX,
        baseTiltZ: tiltZ,
        scale: wScale,
        activeScale: wScale.clone(),
        phase: rng() * Math.PI * 2,
        // Animate visible hero-zone tufts; distant outer tufts stay fast & static
        stiffness: Math.abs(z) < 5.6 && Math.abs(x) < 2.8 ? 0.9 + rng() * 0.4 : 0.0,
        densityThreshold: 0.30 + rng() * 0.95,
        visible: true,
      });
      idx++;
    };

    // 1. Dense multi-blade grass, clover & straw tufts bordering BOTH shoulders of the hero raised mulch bed
    for (let i = 0; i < 275; i++) {
      const side = rng() < 0.62 ? -1 : 1;
      const x = SCENE_LAYOUT.heroRowX + side * (0.245 + rng() * 0.085);
      const z = (rng() * 2 - 1) * 8.2;
      addTuft(x, 0.004, z, 0.52, 1.08, 0.92);
    }

    // 2. Low mowed grass & clover tufts along the center grassy median strip between twin robot wheel ruts
    for (let i = 0; i < 165; i++) {
      const x = (rng() * 2 - 1) * 0.082;
      const z = (rng() * 2 - 1) * 8.0;
      addTuft(x, -0.002, z, 0.42, 0.72, 0.46, true);
    }

    // 3. Lush mowed turf tufts along the left grassy margin of the robot walking lane
    for (let i = 0; i < 185; i++) {
      const x = -0.27 - rng() * 0.56;
      const z = (rng() * 2 - 1) * 8.4;
      addTuft(x, -0.001, z, 0.50, 0.96, 0.65);
    }

    // 4. Extra lush weeds & straw hugging every hero cedar trellis post base
    for (const pz of SCENE_LAYOUT.trellisPostZ) {
      for (let k = 0; k < 6; k++) {
        const a = rng() * Math.PI * 2;
        const rad = 0.055 + rng() * 0.095;
        addTuft(
          SCENE_LAYOUT.heroRowX + Math.cos(a) * rad,
          SCENE_LAYOUT.heroBedHeight - 0.012,
          pz + Math.sin(a) * rad,
          0.48,
          0.92,
          0.95,
        );
      }
    }

    // 5. Dense ground grass & clover borders along flanking berry beds
    for (const rx of SCENE_LAYOUT.flankingRowX) {
      for (let i = 0; i < 95; i++) {
        const side = rng() < 0.5 ? -1 : 1;
        const x = rx + side * (0.24 + rng() * 0.22);
        const z = (rng() * 2 - 1) * 8.5;
        addTuft(x, 0.0, z, 0.62, 1.28, 0.88);
      }
    }

    weedInst.count = idx;
    weedInst.instanceMatrix.needsUpdate = true;
    if (weedInst.instanceColor) weedInst.instanceColor.needsUpdate = true;
    this.weedMesh = weedInst;
    this.group.add(weedInst);
    this.disposables.push(tuftGeo);
  }

  /** 8. Organic lacy multi-layered deciduous woodland treeline & perimeter farm fence (ZERO spherical lollipop trees!) */
  private buildDistantTreeLineAndFence(): void {
    const rng = createRng(11491);
    const treeCount = 148;

    // Tapered branching trunk + forked upper limbs (visible naturally through lower leafy gaps)
    const mainTrunk = new THREE.CylinderGeometry(0.11, 0.24, 3.3, 6, 1);
    mainTrunk.translate(0, 1.65, 0);
    const limb1 = new THREE.CylinderGeometry(0.055, 0.10, 1.9, 5, 1);
    limb1.rotateZ(0.46);
    limb1.translate(-0.42, 3.1, 0.12);
    const limb2 = new THREE.CylinderGeometry(0.05, 0.095, 1.8, 5, 1);
    limb2.rotateZ(-0.42);
    limb2.rotateY(1.2);
    limb2.translate(0.38, 3.05, -0.18);
    const trunkGeo = this.mergeSimpleGeometries([mainTrunk, limb1, limb2]);
    mainTrunk.dispose();
    limb1.dispose();
    limb2.dispose();

    const trunkMat = new THREE.MeshStandardMaterial({
      color: 0x3e3124,
      roughness: 0.94,
      metalness: 0.0,
      envMapIntensity: 0.22,
    });

    // Build asymmetric multi-layered crossed & staggered lacy leafy canopy cards (broken ragged crown edge, zero spheres!)
    const makeCrownCard = (
      w: number,
      h: number,
      yaw: number,
      tiltX: number,
      tiltZ: number,
      ox: number,
      oy: number,
      oz: number,
      shadeBottom: number,
      shadeTop: number,
    ) => {
      const g = new THREE.PlaneGeometry(w, h, 2, 2);
      const p = g.attributes.position as THREE.BufferAttribute;
      const colors = new Float32Array(p.count * 3);
      for (let i = 0; i < p.count; i++) {
        const vx = p.getX(i);
        const vy = p.getY(i);
        // Gentle crown bow so angled views show full canopy volume
        p.setZ(i, -0.08 * (vx * vx * 0.25 + vy * vy * 0.15));
        const vNorm = THREE.MathUtils.clamp((vy + h * 0.5) / h, 0, 1);
        const shade = THREE.MathUtils.lerp(shadeBottom, shadeTop, vNorm);
        // Subtle cool-emerald depth in lower shade -> warm sunlit tint on upper crown
        colors[i * 3] = shade * THREE.MathUtils.lerp(0.84, 1.06, vNorm);
        colors[i * 3 + 1] = shade * THREE.MathUtils.lerp(0.95, 1.04, vNorm);
        colors[i * 3 + 2] = shade * THREE.MathUtils.lerp(0.90, 0.92, vNorm);
      }
      g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
      g.rotateX(tiltX);
      g.rotateZ(tiltZ);
      g.rotateY(yaw);
      g.translate(ox, oy, oz);
      g.computeVertexNormals();
      return g;
    };

    const cardParts = [
      // Lower wider shaded canopy boughs
      makeCrownCard(4.6, 3.8, 0.1, 0.14, 0.06, 0.0, 3.7, 0.0, 0.52, 0.92),
      makeCrownCard(4.5, 3.7, 1.15, -0.12, -0.08, 0.35, 3.5, 0.25, 0.50, 0.90),
      makeCrownCard(4.4, 3.6, 2.25, 0.10, 0.10, -0.32, 3.6, -0.22, 0.52, 0.92),
      // Mid-upper staggered asymmetric crown clusters
      makeCrownCard(3.8, 3.5, 0.65, -0.16, 0.08, 0.65, 4.45, -0.30, 0.62, 1.02),
      makeCrownCard(3.7, 3.4, 1.85, 0.15, -0.10, -0.60, 4.35, 0.35, 0.60, 1.00),
      // Ragged sunlit crown apex tuft (breaks up skyline height organically!)
      makeCrownCard(3.1, 3.0, 2.75, 0.08, 0.06, 0.12, 5.15, 0.08, 0.72, 1.12),
      makeCrownCard(2.9, 2.7, 1.25, -0.10, -0.05, -0.18, 5.00, -0.12, 0.70, 1.08),
    ];
    const crownGeo = this.mergeSimpleGeometriesWithColors(cardParts);
    for (const cp of cardParts) cp.dispose();

    const crownMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: this.textures.treeCanopyCardMap,
      normalMap: this.textures.treeCanopyCardNormal,
      normalScale: new THREE.Vector2(0.55, 0.55),
      alphaTest: 0.40,
      side: THREE.DoubleSide,
      roughness: 0.92,
      metalness: 0.0,
      envMapIntensity: 0.22,
      vertexColors: true,
    });

    const trunkInst = new THREE.InstancedMesh(trunkGeo, trunkMat, treeCount);
    const crownInst = new THREE.InstancedMesh(crownGeo, crownMat, treeCount);
    trunkInst.name = 'DistantTreeTrunks';
    crownInst.name = 'DistantTreeCrowns';

    const dummy = new THREE.Object3D();
    const col = new THREE.Color();

    for (let i = 0; i < treeCount; i++) {
      // Distribute in two staggered rings forming a lush broken Pacific Northwest woodland treeline
      const ring = i < 82 ? 0 : 1;
      const baseAngle = (ring === 0 ? i / 82 : (i - 82) / (treeCount - 82)) * Math.PI * 2;
      const angle = baseAngle + (rng() - 0.5) * 0.13;
      const radius = ring === 0 ? 25 + rng() * 14 : 40 + rng() * 19;

      const x = Math.cos(angle) * radius;
      const z = Math.sin(angle) * radius;
      const groundY = this.getTerrainElevation(x, z);
      // Organic tree height & width variety so skyline undulates naturally with sky peeks
      const heightScale = (ring === 0 ? 0.65 : 0.92) + rng() * 0.75;
      const widthScale = heightScale * (0.85 + rng() * 0.40);

      dummy.position.set(x, groundY - 0.18, z);
      dummy.rotation.set((rng() - 0.5) * 0.09, rng() * Math.PI * 2, (rng() - 0.5) * 0.09);
      dummy.scale.set(widthScale, heightScale, widthScale * (0.88 + rng() * 0.24));
      dummy.updateMatrix();
      trunkInst.setMatrixAt(i, dummy.matrix);
      crownInst.setMatrixAt(i, dummy.matrix);

      // Rich natural woodland palette: dark forest spruce/alder greens mixed with warm sunlit deciduous crowns
      const isWarmTree = rng() < 0.18;
      if (isWarmTree) {
        col.setHSL(0.20 + rng() * 0.05, 0.30 + rng() * 0.14, 0.44 + rng() * 0.16);
      } else {
        col.setHSL(0.29 + (rng() - 0.5) * 0.06, 0.24 + rng() * 0.16, 0.34 + rng() * 0.20);
      }
      crownInst.setColorAt(i, col);
    }

    trunkInst.instanceMatrix.needsUpdate = true;
    crownInst.instanceMatrix.needsUpdate = true;
    if (crownInst.instanceColor) crownInst.instanceColor.needsUpdate = true;
    this.group.add(trunkInst, crownInst);
    this.disposables.push(trunkGeo, trunkMat, crownGeo, crownMat);

    // Perimeter rustic wooden post-and-rail farm fence framing the berry plot
    this.buildPerimeterFence();
  }

  private buildPerimeterFence(): void {
    const fenceX = 13.5;
    const fenceZ = 13.5;
    const step = 3.0;
    const postPts: Array<[number, number]> = [];

    for (let z = -fenceZ; z <= fenceZ; z += step) {
      postPts.push([-fenceX, z], [fenceX, z]);
    }
    for (let x = -fenceX + step; x <= fenceX - step; x += step) {
      postPts.push([x, -fenceZ], [x, fenceZ]);
    }

    const fPostGeo = this.createWeatheredPostGeometry(0.055, 0.05, 1.15);
    const fPostInst = new THREE.InstancedMesh(fPostGeo, this.woodMat, postPts.length);
    fPostInst.name = 'PerimeterFencePosts';
    const dummy = new THREE.Object3D();

    for (let i = 0; i < postPts.length; i++) {
      const [x, z] = postPts[i];
      dummy.position.set(x, this.getTerrainElevation(x, z) - 0.05, z);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      fPostInst.setMatrixAt(i, dummy.matrix);
    }
    fPostInst.instanceMatrix.needsUpdate = true;
    this.group.add(fPostInst);
    this.disposables.push(fPostGeo);

    // Two horizontal split rails along each of the 4 sides
    const span = fenceX * 2;
    const railXGeo = new THREE.BoxGeometry(span, 0.065, 0.032);
    const railZGeo = new THREE.BoxGeometry(0.032, 0.065, span);
    this.fillVertexColor(railXGeo, 0.88, 0.85, 0.8);
    this.fillVertexColor(railZGeo, 0.88, 0.85, 0.8);
    this.disposables.push(railXGeo, railZGeo);

    for (const ry of [0.46, 0.92]) {
      for (const s of [-1, 1]) {
        const rxMesh = new THREE.Mesh(railXGeo, this.woodMat);
        rxMesh.position.set(0, ry, s * fenceZ);
        this.group.add(rxMesh);

        const rzMesh = new THREE.Mesh(railZGeo, this.woodMat);
        rzMesh.position.set(s * fenceX, ry, 0);
        this.group.add(rzMesh);
      }
    }
  }

  /** Register static Rapier3D ground plane, raised beds, and trellis post colliders */
  public tryRegisterPhysics(): void {
    if (this.physicsRegistered || !this.physics || !this.physics.ready) return;

    const R = this.physics.rapier;
    const world = this.physics.world;
    const terrainGroup = DefaultCollisionMasks.terrain;

    // 1. Main flat farm ground plane collider (top surface at EXACTLY y = 0.0, 1m thick to prevent tunneling)
    const groundBody = world.createRigidBody(R.RigidBodyDesc.fixed().setTranslation(0, -0.5, 0));
    const groundColDesc = R.ColliderDesc.cuboid(60.0, 0.5, 60.0)
      .setCollisionGroups(terrainGroup)
      .setFriction(0.92)
      .setRestitution(0.06);
    const groundCol = world.createCollider(groundColDesc, groundBody);
    this.physics.registerColliderTag(groundCol.handle, { kind: 'terrain', id: 'farm_ground' });
    this.registeredBodies.push(groundBody);
    this.registeredColliders.push(groundCol);

    // 2. Raised soil/mulch bed static colliders (hero row + nearest flanking rows) so dropped berries rest on mulch
    const bedHalfW = SCENE_LAYOUT.heroBedWidth * 0.5;
    const bedHalfH = SCENE_LAYOUT.heroBedHeight * 0.5;
    const bedHalfLen = SCENE_LAYOUT.rowHalfLength + 0.3;

    const physicsBedRows = [SCENE_LAYOUT.heroRowX, -1.48, 2.28];
    for (let idx = 0; idx < physicsBedRows.length; idx++) {
      const rx = physicsBedRows[idx];
      const bedBody = world.createRigidBody(
        R.RigidBodyDesc.fixed().setTranslation(rx, bedHalfH, 0),
      );
      const bedCol = world.createCollider(
        R.ColliderDesc.cuboid(bedHalfW, bedHalfH, bedHalfLen)
          .setCollisionGroups(terrainGroup)
          .setFriction(0.95)
          .setRestitution(0.04),
        bedBody,
      );
      this.physics.registerColliderTag(bedCol.handle, {
        kind: 'terrain',
        id: idx === 0 ? 'hero_raised_bed' : `flanking_bed_${idx}`,
      });
      this.registeredBodies.push(bedBody);
      this.registeredColliders.push(bedCol);
    }

    // 3. Hero trellis wooden post static colliders (placed cleanly clear of hero bushes per SCENE_LAYOUT)
    for (let i = 0; i < SCENE_LAYOUT.trellisPostZ.length; i++) {
      const pz = SCENE_LAYOUT.trellisPostZ[i];
      const postBody = world.createRigidBody(
        R.RigidBodyDesc.fixed().setTranslation(SCENE_LAYOUT.heroRowX, 0.72, pz),
      );
      const postCol = world.createCollider(
        R.ColliderDesc.cylinder(0.68, 0.042)
          .setCollisionGroups(terrainGroup)
          .setFriction(0.75)
          .setRestitution(0.1)
          .setContactSkin(TRELLIS_BERRY_CONTACT_SKIN_M),
        postBody,
      );
      this.physics.registerColliderTag(postCol.handle, {
        kind: 'terrain',
        id: `trellis_post_${i}`,
      });
      this.registeredBodies.push(postBody);
      this.registeredColliders.push(postCol);
    }

    // 4. Every other RIGID trellis part the robot collides with (hero + left flanking crossbars, steel guide wires,
    //    flanking posts) as static Rapier colliders 1:1 with the robot primitives, so a dropped berry lands on /
    //    rolls off them instead of falling through (berry bodies are CCD-enabled, so the 2.2 mm wires cannot tunnel)
    const tmpDir = new THREE.Vector3();
    const tmpQuat = new THREE.Quaternion();
    const yAxis = new THREE.Vector3(0, 1, 0);
    for (let i = 0; i < this.solidColliders.length; i++) {
      const p = this.solidColliders[i];
      if (p.rigid !== true || (p.role !== 'post' && p.role !== 'wire')) continue;
      // Hero posts already have their cylinder collider above
      if (p.id.startsWith('trellis_post_')) continue;
      let body: RAPIER.RigidBody;
      let col: RAPIER.Collider;
      if (p.kind === 'box' && p.center && p.halfExtents) {
        const q = p.quat ?? [0, 0, 0, 1];
        body = world.createRigidBody(
          R.RigidBodyDesc.fixed()
            .setTranslation(p.center[0], p.center[1], p.center[2])
            .setRotation({ x: q[0], y: q[1], z: q[2], w: q[3] }),
        );
        col = world.createCollider(
          R.ColliderDesc.cuboid(p.halfExtents[0], p.halfExtents[1], p.halfExtents[2])
            .setCollisionGroups(terrainGroup)
            .setFriction(0.75)
            .setRestitution(0.1)
            .setContactSkin(TRELLIS_BERRY_CONTACT_SKIN_M),
          body,
        );
      } else if (p.kind === 'capsule' && p.a && p.b && p.radius !== undefined && p.radius > 0) {
        tmpDir.set(p.b[0] - p.a[0], p.b[1] - p.a[1], p.b[2] - p.a[2]);
        const len = tmpDir.length();
        if (len < 1e-6) continue;
        tmpQuat.setFromUnitVectors(yAxis, tmpDir.multiplyScalar(1 / len));
        body = world.createRigidBody(
          R.RigidBodyDesc.fixed()
            .setTranslation((p.a[0] + p.b[0]) * 0.5, (p.a[1] + p.b[1]) * 0.5, (p.a[2] + p.b[2]) * 0.5)
            .setRotation({ x: tmpQuat.x, y: tmpQuat.y, z: tmpQuat.z, w: tmpQuat.w }),
        );
        const isWire = p.role === 'wire';
        col = world.createCollider(
          R.ColliderDesc.capsule(len * 0.5, p.radius)
            .setCollisionGroups(terrainGroup)
            .setFriction(isWire ? 0.45 : 0.75)
            .setRestitution(isWire ? 0.15 : 0.1)
            .setContactSkin(TRELLIS_BERRY_CONTACT_SKIN_M),
          body,
        );
      } else {
        continue;
      }
      this.physics.registerColliderTag(col.handle, { kind: 'terrain', id: p.id });
      this.registeredBodies.push(body);
      this.registeredColliders.push(col);
    }

    if (!this.physicsEnabled) {
      for (const col of this.registeredColliders) {
        col.setEnabled(false);
      }
    }

    this.physicsRegistered = true;
  }

  /** Enable or disable all Orchard Rapier3D ground, raised-bed, and trellis-post colliders (e.g. off in Focus Lab) */
  public setPhysicsEnabled(enabled: boolean): void {
    this.physicsEnabled = enabled;
    for (const col of this.registeredColliders) {
      col.setEnabled(enabled);
    }
  }

  /** Modulate soil, mulch, grass, wood & foliage wetness (richly textured damp sheen, never plastic sheet!) */
  public setWetness(wetness: number): void {
    const w = THREE.MathUtils.clamp(wetness, 0, 1);

    this.soilMat.color.copy(this.drySoilColor).lerp(this.wetSoilColor, w);
    this.soilMat.roughness = THREE.MathUtils.lerp(0.94, 0.52, w);
    this.soilMat.envMapIntensity = THREE.MathUtils.lerp(0.72, 0.46, w);

    this.mulchMat.color.copy(this.dryMulchColor).lerp(this.wetMulchColor, w);
    this.mulchMat.roughness = THREE.MathUtils.lerp(0.90, 0.56, w);
    this.mulchMat.envMapIntensity = THREE.MathUtils.lerp(0.68, 0.44, w);

    this.mulchChipMat.color.setScalar(THREE.MathUtils.lerp(1.0, 0.65, w));
    this.mulchChipMat.roughness = THREE.MathUtils.lerp(0.92, 0.56, w);

    // Preserve rich mowed-grass & wheel-track texture in rain (roughnessMap drives ~0.35 mud vs ~0.58 grass)
    this.laneMat.color.copy(this.dryLaneColor).lerp(this.wetLaneColor, w);
    this.laneMat.roughness = THREE.MathUtils.lerp(0.94, 0.62, w);
    this.laneMat.envMapIntensity = THREE.MathUtils.lerp(0.72, 0.42, w);

    this.fieldMat.roughness = THREE.MathUtils.lerp(0.92, 0.66, w);
    this.fieldMat.envMapIntensity = THREE.MathUtils.lerp(0.62, 0.40, w);

    this.woodMat.color.copy(this.dryWoodColor).lerp(this.wetWoodColor, w);
    this.woodMat.roughness = THREE.MathUtils.lerp(0.86, 0.54, w);

    // Keep background flanking hedges naturally matte (>= 0.66) even in rain
    this.flankingFoliageMat.roughness = THREE.MathUtils.lerp(0.88, 0.68, w);
    this.flankingSprayMat.roughness = THREE.MathUtils.lerp(0.78, 0.66, w);
    this.weedMat.roughness = THREE.MathUtils.lerp(0.82, 0.58, w);
  }

  /**
   * Dynamically thicken or thin flanking commercial berry hedgerows, background berry clusters,
   * and ground foliage to match `PlantPhysicsConfig.plantationDensity` (0.5 Sparse .. 2.5 Jungle).
   */
  public setPlantationDensity(density: number): void {
    const d = THREE.MathUtils.clamp(density, 0.45, 2.6);
    this.plantationDensity = d;
    const t = THREE.MathUtils.clamp((d - 0.5) / 2.0, 0, 1);

    // 1. Flanking inner hedgerow bush cores
    if (this.flankingBushMesh && this.flankingBushData.length > 0) {
      const volScaleY = THREE.MathUtils.lerp(0.76, 1.24, t);
      const volScaleZ = THREE.MathUtils.lerp(0.76, 1.32, t);
      const volScaleX = THREE.MathUtils.lerp(0.80, 1.22, t);

      for (let i = 0; i < this.flankingBushData.length; i++) {
        const item = this.flankingBushData[i];
        const ramp = THREE.MathUtils.clamp((d - item.densityThreshold) / 0.28, 0, 1);
        item.visible = ramp > 0.01;
        if (!item.visible) {
          item.activeScale.set(0, 0, 0);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat.identity(), this.zeroScale);
        } else {
          // Keep left-adjacent row (-1.48) laterally trimmed so Hero camera (-0.88) stays clear in Jungle mode!
          const sxMult = item.isLeftAdjacent ? Math.min(1.06, volScaleX) : volScaleX;
          const appear = 0.45 + 0.55 * ramp;
          item.activeScale.set(
            item.scale.x * sxMult * appear,
            item.scale.y * volScaleY * appear,
            item.scale.z * volScaleZ * appear,
          );
          this.tmpEuler.set(item.baseTiltX, item.baseRotationY, item.baseTiltZ);
          this.tmpQuat.setFromEuler(this.tmpEuler);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat, item.activeScale);
        }
        this.flankingBushMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.flankingBushMesh.instanceMatrix.needsUpdate = true;
    }

    // 2. Flanking drooping serrated leaf sprays
    if (this.flankingSprayMesh && this.flankingSprayData.length > 0) {
      const sprayMult = THREE.MathUtils.lerp(0.78, 1.26, t);

      for (let i = 0; i < this.flankingSprayData.length; i++) {
        const item = this.flankingSprayData[i];
        const ramp = THREE.MathUtils.clamp((d - item.densityThreshold) / 0.25, 0, 1);
        item.visible = ramp > 0.01;
        if (!item.visible) {
          item.activeScale.set(0, 0, 0);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat.identity(), this.zeroScale);
        } else {
          const sxMult = item.isLeftAdjacent ? Math.min(1.08, sprayMult) : sprayMult;
          const appear = 0.5 + 0.5 * ramp;
          item.activeScale.set(
            item.scale.x * sxMult * appear,
            item.scale.y * sprayMult * appear,
            item.scale.z * sprayMult * appear,
          );
          this.tmpEuler.set(item.baseTiltX, item.baseRotationY, item.baseTiltZ);
          this.tmpQuat.setFromEuler(this.tmpEuler);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat, item.activeScale);
        }
        this.flankingSprayMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.flankingSprayMesh.instanceMatrix.needsUpdate = true;
    }

    // 3. Clustered background berry flecks on neighboring rows
    if (this.flankingFleckMesh && this.flankingFleckData.length > 0) {
      const fleckBoost = THREE.MathUtils.lerp(0.88, 1.18, t);
      this.tmpQuat.identity();

      for (let i = 0; i < this.flankingFleckData.length; i++) {
        const f = this.flankingFleckData[i];
        const ramp = THREE.MathUtils.clamp((d - f.densityThreshold) / 0.22, 0, 1);
        if (ramp <= 0.01) {
          this.tmpMatrix.compose(f.position, this.tmpQuat, this.zeroScale);
        } else {
          const s = (0.55 + 0.45 * ramp) * fleckBoost;
          this.tmpScale.set(f.scale.x * s, f.scale.y * s, f.scale.z * s);
          this.tmpMatrix.compose(f.position, this.tmpQuat, this.tmpScale);
        }
        this.flankingFleckMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.flankingFleckMesh.instanceMatrix.needsUpdate = true;
    }

    // 4. Subtle lushness scaling on ground grass/clover tufts
    if (this.weedMesh && this.weedData.length > 0) {
      const weedMult = THREE.MathUtils.lerp(0.82, 1.18, t);
      for (let i = 0; i < this.weedData.length; i++) {
        const item = this.weedData[i];
        const show = d >= item.densityThreshold * 0.72;
        item.visible = show;
        if (!show) {
          item.activeScale.set(0, 0, 0);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat.identity(), this.zeroScale);
        } else {
          item.activeScale.set(
            item.scale.x * weedMult,
            item.scale.y * weedMult,
            item.scale.z * weedMult,
          );
          this.tmpEuler.set(item.baseTiltX, item.baseRotationY, item.baseTiltZ);
          this.tmpQuat.setFromEuler(this.tmpEuler);
          this.tmpMatrix.compose(item.basePosition, this.tmpQuat, item.activeScale);
        }
        this.weedMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.weedMesh.instanceMatrix.needsUpdate = true;
    }
  }

  public getPlantationDensity(): number {
    return this.plantationDensity;
  }

  /**
   * Precomputed zero-alloc primitives: rigid ground/raised beds, trellis posts/crossbars and steel guide wires
   * (`trellis_wire_steel_*`, robot obstacles), plus the non-rigid 8 mm plant-side wire proxies (`trellis_wire_*`).
   */
  public getSolidColliders(): SolidCollisionPrimitive[] {
    return this.physicsEnabled ? this.solidColliders : FarmEnvironment.EMPTY_COLLIDERS;
  }

  /** Animate subtle wind sway on instanced ground weeds and flanking berry bushes */
  public update(_dt: number, elapsedSec: number, windField: WindField): void {
    if (!this.physicsRegistered) {
      this.tryRegisterPhysics();
    }

    const speed = windField.getSpeedMs();
    const gust = windField.getGustiness();

    // When wind is zero, restore exact rest pose once and stay 100% still
    if (speed <= 0.001) {
      if (this.wasWindMoving) {
        this.wasWindMoving = false;
        this.setPlantationDensity(this.plantationDensity);
      }
      return;
    }
    this.wasWindMoving = true;

    // 1. Animate ground weeds/clover tufts with calm natural breeze
    if (this.weedMesh && this.weedData.length > 0) {
      const windMag = Math.min(0.85, speed * 0.08);
      const meanVec = windField.getMeanWindVector(this.tmpWind);
      const dirX = meanVec.x / speed;
      const dirZ = meanVec.z / speed;

      for (let i = 0; i < this.weedData.length; i++) {
        const d = this.weedData[i];
        if (!d.visible || d.stiffness <= 0) continue; // Skip hidden or distant outer tufts
        const wave =
          Math.sin(elapsedSec * (2.2 + speed * 0.35) + d.phase + d.basePosition.z * 0.9) *
          (0.35 + gust * 0.55);
        const lean = (windMag * 0.14 + wave * windMag * 0.11) / d.stiffness;

        this.tmpEuler.set(
          d.baseTiltX + dirZ * lean,
          d.baseRotationY,
          d.baseTiltZ - dirX * lean,
        );
        this.tmpQuat.setFromEuler(this.tmpEuler);
        this.tmpMatrix.compose(d.basePosition, this.tmpQuat, d.activeScale);
        this.weedMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.weedMesh.instanceMatrix.needsUpdate = true;
    }

    // 2. Animate flanking berry bush canopies with calm rolling gusts
    if (this.flankingBushMesh && this.flankingBushData.length > 0) {
      const meanVec = windField.getMeanWindVector(this.tmpWind);
      const dirX = meanVec.x / speed;
      const dirZ = meanVec.z / speed;

      for (let i = 0; i < this.flankingBushData.length; i++) {
        const d = this.flankingBushData[i];
        if (!d.visible || d.stiffness < 0.5) continue; // Only animate visible near/mid rows for crisp 60fps
        const gf = windField.sampleGustFactor(d.basePosition.x, d.basePosition.z, elapsedSec);
        const osc = Math.sin(elapsedSec * (1.6 + speed * 0.22) + d.phase) * 0.022 * gf;
        const tilt = Math.min(0.14, gf * 0.065 + osc);

        this.tmpEuler.set(
          d.baseTiltX + dirZ * tilt,
          d.baseRotationY,
          d.baseTiltZ - dirX * tilt,
        );
        this.tmpQuat.setFromEuler(this.tmpEuler);
        this.tmpMatrix.compose(d.basePosition, this.tmpQuat, d.activeScale);
        this.flankingBushMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.flankingBushMesh.instanceMatrix.needsUpdate = true;
    }

    // 3. Animate airy serrated flanking leaf sprays with gentle wind flutter
    if (this.flankingSprayMesh && this.flankingSprayData.length > 0) {
      const meanVec = windField.getMeanWindVector(this.tmpWind);
      const dirX = meanVec.x / speed;
      const dirZ = meanVec.z / speed;

      for (let i = 0; i < this.flankingSprayData.length; i++) {
        const d = this.flankingSprayData[i];
        if (!d.visible || d.stiffness < 0.5) continue;
        const gf = windField.sampleGustFactor(d.basePosition.x, d.basePosition.z, elapsedSec);
        const flutter =
          Math.sin(elapsedSec * (2.1 + speed * 0.30) + d.phase + d.basePosition.z * 0.7) *
          0.038 *
          gf;
        const tilt = Math.min(0.20, (gf * 0.085 + flutter) / d.stiffness);

        this.tmpEuler.set(
          d.baseTiltX + dirZ * tilt,
          d.baseRotationY,
          d.baseTiltZ - dirX * tilt,
        );
        this.tmpQuat.setFromEuler(this.tmpEuler);
        this.tmpMatrix.compose(d.basePosition, this.tmpQuat, d.activeScale);
        this.flankingSprayMesh.setMatrixAt(i, this.tmpMatrix);
      }
      this.flankingSprayMesh.instanceMatrix.needsUpdate = true;
    }
  }

  private fillVertexColor(geo: THREE.BufferGeometry, r: number, g: number, b: number): void {
    const count = geo.attributes.position.count;
    const colors = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  }

  /** Lightweight non-indexed BufferGeometry merger for static procedural shapes */
  private mergeSimpleGeometries(geometries: THREE.BufferGeometry[]): THREE.BufferGeometry {
    const nonIndexed = geometries.map((g) => (g.index ? g.toNonIndexed() : g));
    let totalVerts = 0;
    let hasUv = true;
    for (const g of nonIndexed) {
      totalVerts += g.attributes.position.count;
      if (!g.attributes.uv) hasUv = false;
    }

    const positions = new Float32Array(totalVerts * 3);
    const normals = new Float32Array(totalVerts * 3);
    const uvs = hasUv ? new Float32Array(totalVerts * 2) : null;

    let offset = 0;
    for (const g of nonIndexed) {
      if (!g.attributes.normal) g.computeVertexNormals();
      const posArr = g.attributes.position.array as Float32Array;
      const normArr = g.attributes.normal.array as Float32Array;
      positions.set(posArr, offset * 3);
      normals.set(normArr, offset * 3);
      if (uvs && g.attributes.uv) {
        uvs.set(g.attributes.uv.array as Float32Array, offset * 2);
      }
      offset += g.attributes.position.count;
      if (!geometries.includes(g)) {
        g.dispose();
      }
    }

    const merged = new THREE.BufferGeometry();
    merged.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    merged.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    if (uvs) {
      merged.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    }
    return merged;
  }

  /** Non-indexed BufferGeometry merger preserving vertex colors for shaded canopy cards */
  private mergeSimpleGeometriesWithColors(geometries: THREE.BufferGeometry[]): THREE.BufferGeometry {
    const nonIndexed = geometries.map((g) => (g.index ? g.toNonIndexed() : g));
    let totalVerts = 0;
    let hasUv = true;
    for (const g of nonIndexed) {
      totalVerts += g.attributes.position.count;
      if (!g.attributes.uv) hasUv = false;
    }

    const positions = new Float32Array(totalVerts * 3);
    const normals = new Float32Array(totalVerts * 3);
    const colors = new Float32Array(totalVerts * 3);
    const uvs = hasUv ? new Float32Array(totalVerts * 2) : null;

    let offset = 0;
    for (const g of nonIndexed) {
      if (!g.attributes.normal) g.computeVertexNormals();
      positions.set(g.attributes.position.array as Float32Array, offset * 3);
      normals.set(g.attributes.normal.array as Float32Array, offset * 3);
      if (g.attributes.color) {
        colors.set(g.attributes.color.array as Float32Array, offset * 3);
      } else {
        colors.fill(1.0, offset * 3, (offset + g.attributes.position.count) * 3);
      }
      if (uvs && g.attributes.uv) {
        uvs.set(g.attributes.uv.array as Float32Array, offset * 2);
      }
      offset += g.attributes.position.count;
      if (!geometries.includes(g)) {
        g.dispose();
      }
    }

    const merged = new THREE.BufferGeometry();
    merged.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    merged.setAttribute('normal', new THREE.BufferAttribute(normals, 3));
    merged.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    if (uvs) {
      merged.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
    }
    return merged;
  }

  public dispose(): void {
    if (this.physics && this.physics.ready) {
      for (const col of this.registeredColliders) {
        this.physics.removeCollider(col);
      }
      for (const body of this.registeredBodies) {
        this.physics.removeRigidBody(body);
      }
    }
    this.registeredColliders.length = 0;
    this.registeredBodies.length = 0;
    for (const d of this.disposables) {
      d.dispose();
    }
    this.disposables.length = 0;
  }
}
