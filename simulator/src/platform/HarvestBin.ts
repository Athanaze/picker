import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  SCENE_LAYOUT,
  type BinInteriorBounds,
  type IPhysicsWorld,
  type SolidCollisionPrimitive,
  type Vec3Tuple,
  type WorldPose,
} from '../types/sim';
import type { PlatformTexturePack } from './PlatformTextures';

export interface BinFrameDelta {
  /** True when the bin moved or rotated since the previous frame. */
  moved: boolean;
  /** Rigid transform mapping a point in the previous bin world frame to the current bin world frame. */
  deltaMatrix: THREE.Matrix4;
  /** Linear world-space displacement of the bin origin this frame. */
  deltaPos: THREE.Vector3;
  /** World-space orientation delta quaternion this frame. */
  deltaQuat: THREE.Quaternion;
  /** Estimated instantaneous bin world linear velocity (m/s). */
  linearVelocity: THREE.Vector3;
  /** Current bin world position. */
  binWorldPos: THREE.Vector3;
  /** Current bin world quaternion. */
  binWorldQuat: THREE.Quaternion;
}

/**
 * Agricultural vented berry harvest punnet crate with:
 * - Real 3D vertex-displaced dimpled dark EVA shock-absorbing foam liner
 * - Continuous chamfered anti-spill collar rim & flared guide funnel
 * - 4 rubberized quick-release corner clamps & ribbed elastomer shock bushings
 * - Thick watertight zero-bounce Rapier3D kinematic compound colliders
 * - Carrier-frame delta helpers for zero-spill berry retention while walking
 */
export class HarvestBin {
  public readonly group = new THREE.Group();

  private readonly physicsWorld: IPhysicsWorld;
  private readonly innerW = SCENE_LAYOUT.binInnerSize[0]; // 0.21 m (X)
  private readonly innerH = SCENE_LAYOUT.binInnerSize[1]; // 0.105 m (Y)
  private readonly innerD = SCENE_LAYOUT.binInnerSize[2]; // 0.155 m (Z)
  private readonly wallT = 0.008;
  private readonly baseT = 0.010;
  private readonly foamT = 0.008;

  private readonly floorTopY: number;
  private readonly wallTopY: number;
  /** Highest visible edge of the beveled top collar / flared guide funnel rim in bin local frame. */
  public readonly rimTopLocalY: number;
  /** Single-source-of-truth local interior cavity bounds shared by solid OBBs, Rapier walls, and bin containment. */
  private readonly interiorBounds: BinInteriorBounds;

  private rigidBody: RAPIER.RigidBody | null = null;
  private colliders: RAPIER.Collider[] = [];
  private physicsEnabled = true;
  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly materials: THREE.Material[] = [];

  private readonly invWorldMatrix = new THREE.Matrix4();
  private readonly prevWorldMatrix = new THREE.Matrix4();
  private readonly prevInvWorldMatrix = new THREE.Matrix4();
  private readonly prevPos = new THREE.Vector3();
  private readonly prevQuat = new THREE.Quaternion();
  private readonly tmpPrevQuatInv = new THREE.Quaternion();
  private readonly tmpLocal = new THREE.Vector3();
  private readonly tmpWorldCenter = new THREE.Vector3();
  private readonly tmpWorldQuat = new THREE.Quaternion();
  private readonly tmpKinTranslation = { x: 0, y: 0, z: 0 };
  private readonly tmpKinRotation = { x: 0, y: 0, z: 0, w: 1 };
  private hasInitializedPose = false;

  /** Pre-allocated zero-GC solid collider pool: 9 rigid hollow bin OBBs + 1 non-rigid foliage guard OBB. */
  private readonly solidColliderSpecs: ReadonlyArray<{
    localCenter: readonly [number, number, number];
    prim: SolidCollisionPrimitive;
  }>;

  private readonly frameDelta: BinFrameDelta = {
    moved: false,
    deltaMatrix: new THREE.Matrix4(),
    deltaPos: new THREE.Vector3(),
    deltaQuat: new THREE.Quaternion(),
    linearVelocity: new THREE.Vector3(),
    binWorldPos: new THREE.Vector3(),
    binWorldQuat: new THREE.Quaternion(),
  };

  private readonly binnedBerryIds = new Set<string>();

  constructor(physicsWorld: IPhysicsWorld, textures: PlatformTexturePack) {
    this.physicsWorld = physicsWorld;
    this.group.name = 'HarvestBin';

    this.floorTopY = this.baseT + this.foamT; // 0.018 m
    this.wallTopY = this.baseT + this.innerH; // 0.115 m
    // Flared guide lip at lipY=wallTopY+0.012 rises +0.0055m -> highest visible rim edge = 0.1325 m
    this.rimTopLocalY = this.wallTopY + 0.0175; // 0.1325 m
    // Inner faces of the modelled rigid wall/rim OBBs (wallX - wallHalfT = 0.104 m, wallZ - wallHalfT = 0.0765 m)
    this.interiorBounds = {
      innerHalfX: (this.innerW + this.wallT) * 0.5 - 0.005,
      innerHalfZ: (this.innerD + this.wallT) * 0.5 - 0.005,
      floorTopY: this.floorTopY,
      wallTopY: this.wallTopY,
      rimTopY: this.wallTopY + 0.017, // 0.132 m (top of rigid rim OBBs)
      foamSinkM: 0.0012,
    };

    this.solidColliderSpecs = this.createSolidColliderPool();
    this.buildVisuals(textures);
    this.ensurePhysics();
  }

  /**
   * Pre-allocates accurate rigid hollow-interior HarvestBin OBBs (floor + 4 walls + 4 top rim bars)
   * matching the modelled wall/rim thickness, plus 1 non-rigid outer foliage guard (`rigid: false`)
   * so leaves never poke into the crate while the robot arm can physically interact with walls, rim, and floor.
   */
  private createSolidColliderPool(): ReadonlyArray<{
    localCenter: readonly [number, number, number];
    prim: SolidCollisionPrimitive;
  }> {
    const outerW = this.innerW + this.wallT * 2; // 0.226 m
    const outerD = this.innerD + this.wallT * 2; // 0.171 m

    const wallHalfT = 0.005; // 10 mm modelled wall/mullion thickness
    const wallSpanY = this.wallTopY - this.baseT; // 0.105 m
    const wallMidY = this.baseT + wallSpanY * 0.5; // 0.0625 m
    const wallX = (this.innerW + this.wallT) * 0.5; // 0.109 m
    const wallZ = (this.innerD + this.wallT) * 0.5; // 0.0815 m

    // Collar + flared top rim spans y = 0.112..0.132 m (20 mm × 20 mm cross-section, zero seam gap to walls)
    const rimMidY = this.wallTopY + 0.007; // 0.122 m
    const rimHalfY = 0.010; // top at 0.132 m, bottom at 0.112 m (overlaps walls by 3 mm)
    const rimHalfT = 0.010; // 20 mm wide rim collar + flared lip
    const rimOuterHalfX = outerW * 0.5 + 0.011; // 0.124 m
    const rimOuterHalfZ = outerD * 0.5 + 0.011; // 0.0965 m

    const makeBox = (
      id: string,
      localCenter: readonly [number, number, number],
      halfExtents: Vec3Tuple,
      rigid: boolean,
    ) => ({
      localCenter,
      prim: {
        id,
        kind: 'box' as const,
        role: 'bin' as const,
        rigid,
        center: [0, 0, 0] as Vec3Tuple,
        halfExtents,
        quat: [0, 0, 0, 1] as [number, number, number, number],
      },
    });

    const foliageBuffer = 0.018;
    const guardHalfX = (outerW + 0.022) * 0.5 + foliageBuffer;
    const guardHalfZ = (outerD + 0.014) * 0.5 + foliageBuffer;
    const guardCenterY = (this.wallTopY + 0.020) * 0.5;
    const guardHalfY = (this.wallTopY + 0.024) * 0.5 + 0.012;

    return [
      // 1. Floor + EVA foam cushion slab (y = 0.000..0.018 m)
      makeBox('platform_bin_floor', [0, this.floorTopY * 0.5, 0], [outerW * 0.5, this.floorTopY * 0.5, outerD * 0.5], true),
      // 2. Four vertical crate walls (y = 0.010..0.115 m, exact hollow cavity 0.208 × 0.153 m)
      makeBox('platform_bin_wall_front', [0, wallMidY, -wallZ], [outerW * 0.5 + 0.001, wallSpanY * 0.5, wallHalfT], true),
      makeBox('platform_bin_wall_back', [0, wallMidY, wallZ], [outerW * 0.5 + 0.001, wallSpanY * 0.5, wallHalfT], true),
      makeBox('platform_bin_wall_left', [-wallX, wallMidY, 0], [wallHalfT, wallSpanY * 0.5, outerD * 0.5 + 0.001], true),
      makeBox('platform_bin_wall_right', [wallX, wallMidY, 0], [wallHalfT, wallSpanY * 0.5, outerD * 0.5 + 0.001], true),
      // 3. Four continuous top collar + flared funnel rim bars (y = 0.112..0.132 m)
      makeBox('platform_bin_rim_front', [0, rimMidY, -(rimOuterHalfZ - rimHalfT)], [rimOuterHalfX, rimHalfY, rimHalfT], true),
      makeBox('platform_bin_rim_back', [0, rimMidY, rimOuterHalfZ - rimHalfT], [rimOuterHalfX, rimHalfY, rimHalfT], true),
      makeBox('platform_bin_rim_left', [-(rimOuterHalfX - rimHalfT), rimMidY, 0], [rimHalfT, rimHalfY, rimOuterHalfZ], true),
      makeBox('platform_bin_rim_right', [rimOuterHalfX - rimHalfT, rimMidY, 0], [rimHalfT, rimHalfY, rimOuterHalfZ], true),
      // 4. Non-rigid outer foliage guard (rigid: false -> consumed by plants only, skipped by robot rigid obstacles)
      makeBox('platform_bin_foliage_guard', [0, guardCenterY, 0], [guardHalfX, guardHalfY, guardHalfZ], false),
    ];
  }

  private trackGeo<T extends THREE.BufferGeometry>(geo: T): T {
    this.geometries.push(geo);
    return geo;
  }

  private trackMat<T extends THREE.Material>(mat: T): T {
    this.materials.push(mat);
    return mat;
  }

  /** Creates a single continuous beveled hollow rectangular collar rim with zero corner box overlap. */
  private createChamferedCollarGeo(
    outerW: number,
    outerD: number,
    innerW: number,
    innerD: number,
    height: number,
    cornerRadius: number,
  ): THREE.ExtrudeGeometry {
    const roundedRectShape = (w: number, d: number, r: number): THREE.Shape => {
      const hw = w * 0.5;
      const hd = d * 0.5;
      const rad = Math.min(r, hw * 0.4, hd * 0.4);
      const s = new THREE.Shape();
      s.moveTo(-hw + rad, -hd);
      s.lineTo(hw - rad, -hd);
      s.quadraticCurveTo(hw, -hd, hw, -hd + rad);
      s.lineTo(hw, hd - rad);
      s.quadraticCurveTo(hw, hd, hw - rad, hd);
      s.lineTo(-hw + rad, hd);
      s.quadraticCurveTo(-hw, hd, -hw, hd - rad);
      s.lineTo(-hw, -hd + rad);
      s.quadraticCurveTo(-hw, -hd, -hw + rad, -hd);
      return s;
    };

    const outer = roundedRectShape(outerW, outerD, cornerRadius);
    const hole = new THREE.Path();
    const ihw = innerW * 0.5;
    const ihd = innerD * 0.5;
    const ir = Math.max(0.003, cornerRadius * 0.45);
    hole.moveTo(-ihw + ir, -ihd);
    hole.lineTo(ihw - ir, -ihd);
    hole.quadraticCurveTo(ihw, -ihd, ihw, -ihd + ir);
    hole.lineTo(ihw, ihd - ir);
    hole.quadraticCurveTo(ihw, ihd, ihw - ir, ihd);
    hole.lineTo(-ihw + ir, ihd);
    hole.quadraticCurveTo(-ihw, ihd, -ihw, ihd - ir);
    hole.lineTo(-ihw, -ihd + ir);
    hole.quadraticCurveTo(-ihw, -ihd, -ihw + ir, -ihd);
    outer.holes.push(hole);

    const geo = new THREE.ExtrudeGeometry(outer, {
      depth: height,
      bevelEnabled: true,
      bevelThickness: 0.0024,
      bevelSize: 0.0022,
      bevelSegments: 2,
      curveSegments: 6,
    });
    geo.rotateX(Math.PI * 0.5);
    geo.translate(0, height * 0.5, 0);
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  /**
   * Builds a genuine 3D vertex-displaced quilted egg-crate EVA foam cushion mattress
   * with subtle per-vertex pocket ambient occlusion so berries visually nestle into soft dimples.
   */
  private createDimpledFoamGeo(w: number, d: number): THREE.PlaneGeometry {
    const segX = 42;
    const segZ = 32;
    const geo = new THREE.PlaneGeometry(w, d, segX, segZ);
    geo.rotateX(-Math.PI * 0.5);

    const pos = geo.attributes.position;
    const colors = new Float32Array(pos.count * 3);
    const cellPitch = 0.0175; // ~17.5 mm cushion cells

    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);

      // Soft quilted egg-crate cushion mounds tapering cleanly at perimeter edges
      const edgeX = Math.min(1, (w * 0.5 - Math.abs(x)) / 0.014);
      const edgeZ = Math.min(1, (d * 0.5 - Math.abs(z)) / 0.014);
      const edgeFade = Math.max(0, Math.min(edgeX, edgeZ));

      const waveA = Math.cos(((x + z) / cellPitch) * Math.PI);
      const waveB = Math.cos(((x - z) / cellPitch) * Math.PI);
      const mound = 0.5 + 0.5 * waveA * waveB; // 0 in valleys, 1 on cushion peaks
      const yDisp = (mound - 0.5) * 0.0034 * edgeFade;
      pos.setY(i, yDisp);

      // Subtle pocket AO darkening in valleys, warm charcoal highlight on dimple crests
      const ao = 0.62 + 0.38 * mound;
      colors[i * 3] = ao;
      colors[i * 3 + 1] = ao;
      colors[i * 3 + 2] = ao * 1.03;
    }

    pos.needsUpdate = true;
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  private buildVisuals(textures: PlatformTexturePack): void {
    const outerW = this.innerW + this.wallT * 2;
    const outerD = this.innerD + this.wallT * 2;

    const crateMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.cratePlastic.map,
        normalMap: textures.cratePlastic.normalMap,
        normalScale: new THREE.Vector2(0.55, 0.55),
        roughnessMap: textures.cratePlastic.roughnessMap,
        roughness: 0.68,
        metalness: 0.03,
      }),
    );

    const rimMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: new THREE.Color('#2a603e'),
        normalMap: textures.cratePlastic.normalMap,
        normalScale: new THREE.Vector2(0.35, 0.35),
        roughness: 0.56,
        metalness: 0.04,
      }),
    );

    const foamMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.foamLiner.map,
        normalMap: textures.foamLiner.normalMap,
        normalScale: new THREE.Vector2(1.15, 1.15),
        roughnessMap: textures.foamLiner.roughnessMap,
        roughness: 0.94,
        metalness: 0.0,
        vertexColors: true,
      }),
    );

    const foamWallMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.foamLiner.map,
        normalMap: textures.foamLiner.normalMap,
        normalScale: new THREE.Vector2(0.95, 0.95),
        roughnessMap: textures.foamLiner.roughnessMap,
        roughness: 0.94,
        metalness: 0.0,
      }),
    );

    const rubberMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1a1d22,
        roughness: 0.88,
        metalness: 0.04,
      }),
    );

    const anodizedClampMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.anodizedAluminum.map,
        roughnessMap: textures.anodizedAluminum.roughnessMap,
        roughness: 0.36,
        metalness: 0.80,
      }),
    );

    const stainlessMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.silverAluminum.map,
        roughness: 0.28,
        metalness: 0.90,
      }),
    );

    const stencilMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.crateStencil,
        roughness: 0.64,
        metalness: 0.03,
      }),
    );

    const addBox = (
      w: number,
      h: number,
      d: number,
      x: number,
      y: number,
      z: number,
      mat: THREE.Material,
      rx = 0,
      rz = 0,
    ): THREE.Mesh => {
      const mesh = new THREE.Mesh(this.trackGeo(new THREE.BoxGeometry(w, h, d)), mat);
      mesh.position.set(x, y, z);
      mesh.rotation.set(rx, 0, rz);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      this.group.add(mesh);
      return mesh;
    };

    // 1. Bottom solid molded floor base plate
    addBox(outerW, this.baseT, outerD, 0, this.baseT * 0.5, 0, crateMat);

    // 2. Four rugged rubberized quick-release mounting clamps & ribbed elastomer shock bushings
    // securing the HarvestBin visibly onto the robot's rear carbon/aluminum deck
    const bushingGeo = this.trackGeo(new THREE.CylinderGeometry(0.011, 0.013, 0.008, 14));
    const bushingRibGeo = this.trackGeo(new THREE.TorusGeometry(0.0115, 0.0018, 6, 14));
    const clampBoltGeo = this.trackGeo(new THREE.CylinderGeometry(0.0036, 0.0036, 0.004, 6));

    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const cx = sx * (outerW * 0.44);
        const cz = sz * (outerD * 0.40);

        // Ribbed black elastomer shock isolator pad under crate corner
        const bushing = new THREE.Mesh(bushingGeo, rubberMat);
        bushing.position.set(cx, -0.002, cz);
        bushing.castShadow = true;
        this.group.add(bushing);

        const rib = new THREE.Mesh(bushingRibGeo, rubberMat);
        rib.rotation.x = Math.PI * 0.5;
        rib.position.set(cx, -0.002, cz);
        this.group.add(rib);

        // Anodized L-bracket quick-release clamp gripping crate skirt flange from deck
        const clampFootX = sx * (outerW * 0.5 + 0.008);
        addBox(0.018, 0.005, 0.022, clampFootX, 0.001, cz, anodizedClampMat);
        addBox(0.006, 0.026, 0.020, sx * (outerW * 0.5 + 0.0035), 0.014, cz, anodizedClampMat);
        // Rubberized upper retention lip hook gripping crate rim rib
        addBox(0.014, 0.006, 0.018, sx * (outerW * 0.5 - 0.001), 0.027, cz, rubberMat);

        // Stainless M4 hex retention bolt on deck flange
        const bolt = new THREE.Mesh(clampBoltGeo, stainlessMat);
        bolt.position.set(sx * (outerW * 0.5 + 0.011), 0.005, cz);
        this.group.add(bolt);
      }
    }

    // 3. Cushioned 3D Dimpled Dark Charcoal EVA Foam Floor Liner + Perimeter Bumper Strips
    // Solid foam backing slab + 3D vertex-displaced egg-crate top cushion surface
    addBox(
      this.innerW - 0.003,
      this.foamT * 0.72,
      this.innerD - 0.003,
      0,
      this.baseT + this.foamT * 0.36,
      0,
      foamWallMat,
    );

    const dimpledFoam = new THREE.Mesh(
      this.createDimpledFoamGeo(this.innerW - 0.004, this.innerD - 0.004),
      foamMat,
    );
    dimpledFoam.name = 'HarvestBinFoamLiner';
    dimpledFoam.position.set(0, this.floorTopY - 0.0012, 0);
    dimpledFoam.receiveShadow = true;
    this.group.add(dimpledFoam);

    // Soft foam perimeter bumper strips along lower inner wall
    const bumperH = 0.024;
    const bumperT = 0.004;
    addBox(
      this.innerW - 0.002,
      bumperH,
      bumperT,
      0,
      this.floorTopY + bumperH * 0.5,
      -(this.innerD * 0.5 - bumperT * 0.5),
      foamWallMat,
    );
    addBox(
      this.innerW - 0.002,
      bumperH,
      bumperT,
      0,
      this.floorTopY + bumperH * 0.5,
      this.innerD * 0.5 - bumperT * 0.5,
      foamWallMat,
    );
    addBox(
      bumperT,
      bumperH,
      this.innerD - 0.006,
      -(this.innerW * 0.5 - bumperT * 0.5),
      this.floorTopY + bumperH * 0.5,
      0,
      foamWallMat,
    );
    addBox(
      bumperT,
      bumperH,
      this.innerD - 0.006,
      this.innerW * 0.5 - bumperT * 0.5,
      this.floorTopY + bumperH * 0.5,
      0,
      foamWallMat,
    );

    // 4. Four rounded-bevel structural corner posts
    const postGeo = this.trackGeo(new THREE.CylinderGeometry(0.011, 0.011, this.innerH + 0.004, 10));
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const post = new THREE.Mesh(postGeo, crateMat);
        post.position.set(
          sx * (outerW * 0.5 - 0.007),
          this.baseT + (this.innerH + 0.004) * 0.5,
          sz * (outerD * 0.5 - 0.007),
        );
        post.castShadow = true;
        post.receiveShadow = true;
        this.group.add(post);
      }
    }

    // 5. Lower solid skirt band + molded side stencil label plaque
    const skirtH = 0.032;
    const skirtY = this.baseT + skirtH * 0.5;
    addBox(outerW - 0.006, skirtH, this.wallT, 0, skirtY, -(this.innerD + this.wallT) * 0.5, crateMat);
    addBox(outerW - 0.006, skirtH, this.wallT, 0, skirtY, (this.innerD + this.wallT) * 0.5, crateMat);
    addBox(this.wallT, skirtH, outerD - 0.006, -(this.innerW + this.wallT) * 0.5, skirtY, 0, crateMat);
    addBox(this.wallT, skirtH, outerD - 0.006, (this.innerW + this.wallT) * 0.5, skirtY, 0, crateMat);

    // Subtle molded stencil on left (-X) and rear (+Z) skirts
    const stencilGeo = this.trackGeo(new THREE.PlaneGeometry(0.105, 0.022));
    const stencilRear = new THREE.Mesh(stencilGeo, stencilMat);
    stencilRear.position.set(0, skirtY, (this.innerD + this.wallT) * 0.5 + this.wallT * 0.5 + 0.0005);
    this.group.add(stencilRear);

    const stencilLeft = new THREE.Mesh(stencilGeo, stencilMat);
    stencilLeft.position.set(-(this.innerW + this.wallT) * 0.5 - this.wallT * 0.5 - 0.0005, skirtY, 0);
    stencilLeft.rotation.y = -Math.PI * 0.5;
    this.group.add(stencilLeft);

    // 6. Ventilated side slats (airflow slots smaller than berry diameter)
    const slatH = 0.012;
    const slatYs = [this.baseT + 0.048, this.baseT + 0.068, this.baseT + 0.088];
    for (const sy of slatYs) {
      addBox(outerW - 0.010, slatH, this.wallT * 0.85, 0, sy, -(this.innerD + this.wallT) * 0.5, crateMat);
      addBox(outerW - 0.010, slatH, this.wallT * 0.85, 0, sy, (this.innerD + this.wallT) * 0.5, crateMat);
      addBox(this.wallT * 0.85, slatH, outerD - 0.010, -(this.innerW + this.wallT) * 0.5, sy, 0, crateMat);
      addBox(this.wallT * 0.85, slatH, outerD - 0.010, (this.innerW + this.wallT) * 0.5, sy, 0, crateMat);
    }

    // Vertical stiffening mullions along walls
    const mullionH = this.innerH - skirtH;
    const mullionY = this.baseT + skirtH + mullionH * 0.5;
    for (const mx of [-0.052, 0.0, 0.052]) {
      addBox(0.010, mullionH, this.wallT * 1.15, mx, mullionY, -(this.innerD + this.wallT) * 0.5, crateMat);
      addBox(0.010, mullionH, this.wallT * 1.15, mx, mullionY, (this.innerD + this.wallT) * 0.5, crateMat);
    }
    for (const mz of [-0.036, 0.036]) {
      addBox(this.wallT * 1.15, mullionH, 0.010, -(this.innerW + this.wallT) * 0.5, mullionY, mz, crateMat);
      addBox(this.wallT * 1.15, mullionH, 0.010, (this.innerW + this.wallT) * 0.5, mullionY, mz, crateMat);
    }

    // 7. Continuous seamless beveled anti-spill top collar rim (zero overlapping corner seams!)
    const collarMesh = new THREE.Mesh(
      this.createChamferedCollarGeo(
        outerW + 0.014,
        outerD + 0.014,
        this.innerW - 0.002,
        this.innerD - 0.002,
        0.013,
        0.012,
      ),
      rimMat,
    );
    collarMesh.position.set(0, this.wallTopY + 0.004, 0);
    collarMesh.castShadow = true;
    collarMesh.receiveShadow = true;
    this.group.add(collarMesh);

    // Flared guide funnel flanges tucked cleanly around beveled collar
    const lipLen = 0.014;
    const lipTilt = 0.54;
    const lipY = this.wallTopY + 0.012;
    addBox(outerW - 0.004, 0.0045, lipLen, 0, lipY, -(this.innerD * 0.5 + 0.010), rimMat, lipTilt, 0);
    addBox(outerW - 0.004, 0.0045, lipLen, 0, lipY, this.innerD * 0.5 + 0.010, rimMat, -lipTilt, 0);
    addBox(lipLen, 0.0045, outerD - 0.004, -(this.innerW * 0.5 + 0.010), lipY, 0, rimMat, 0, -lipTilt);
    addBox(lipLen, 0.0045, outerD - 0.004, this.innerW * 0.5 + 0.010, lipY, 0, rimMat, 0, lipTilt);

    // Molded ergonomic side grip handles with recessed undersides
    for (const sx of [-1, 1]) {
      addBox(0.012, 0.010, 0.064, sx * (outerW * 0.5 + 0.008), this.wallTopY - 0.016, 0, rimMat);
    }
  }

  /**
   * Builds thick watertight zero-bounce Rapier3D kinematic compound colliders
   * with high EVA-foam friction so dropped raspberries settle immediately and
   * never tunnel or bounce out while the mobile base moves.
   */
  public ensurePhysics(): void {
    if (this.rigidBody || !this.physicsWorld.ready) return;

    const R = this.physicsWorld.rapier;
    const world = this.physicsWorld.world;

    const pos = this.group.position;
    const q = this.group.quaternion;
    const bodyDesc = R.RigidBodyDesc.kinematicPositionBased()
      .setTranslation(pos.x, pos.y, pos.z)
      .setRotation({ x: q.x, y: q.y, z: q.z, w: q.w });

    this.rigidBody = world.createRigidBody(bodyDesc);
    this.rigidBody.setEnabled(this.physicsEnabled);

    const addPart = (
      subId: string,
      hx: number,
      hy: number,
      hz: number,
      tx: number,
      ty: number,
      tz: number,
      friction: number,
      restitution: number,
      rotEuler?: [number, number, number],
      maxFrictionRule = false,
    ) => {
      if (!this.rigidBody) return;
      const desc = R.ColliderDesc.cuboid(hx, hy, hz)
        .setTranslation(tx, ty, tz)
        .setFriction(friction)
        .setRestitution(restitution)
        .setRestitutionCombineRule(R.CoefficientCombineRule.Min)
        .setCollisionGroups(DefaultCollisionMasks.harvestBin);

      if (maxFrictionRule) {
        desc.setFrictionCombineRule(R.CoefficientCombineRule.Max);
      }

      if (rotEuler) {
        const rq = new THREE.Quaternion().setFromEuler(
          new THREE.Euler(rotEuler[0], rotEuler[1], rotEuler[2]),
        );
        desc.setRotation({ x: rq.x, y: rq.y, z: rq.z, w: rq.w });
      }

      const collider = world.createCollider(desc, this.rigidBody);
      collider.setEnabled(this.physicsEnabled);
      this.colliders.push(collider);
      this.physicsWorld.registerColliderTag(collider.handle, {
        kind: 'harvest_bin',
        id: 'harvest_bin',
        subId,
      });
    };

    // 1. Extra-thick grippy EVA foam floor slab (44mm thick extending downward from foam top)
    const floorHalfThick = 0.022;
    addPart(
      'floor',
      this.innerW * 0.5 + 0.026,
      floorHalfThick,
      this.innerD * 0.5 + 0.026,
      0,
      this.floorTopY - floorHalfThick,
      0,
      1.45,
      0.0,
      undefined,
      true,
    );

    // 2. Four thick watertight side walls (30-34mm thick extending outward from inner cavity)
    const wallSpanH = this.wallTopY - this.floorTopY + 0.028;
    const wallCenterY = this.floorTopY + (this.wallTopY - this.floorTopY) * 0.5 + 0.002;
    const sideHalfT = 0.017;
    const fbHalfT = 0.015;

    addPart(
      'wall_left',
      sideHalfT,
      wallSpanH * 0.5,
      this.innerD * 0.5 + fbHalfT * 2,
      -(this.innerW * 0.5 + sideHalfT),
      wallCenterY,
      0,
      0.95,
      0.0,
    );
    addPart(
      'wall_right',
      sideHalfT,
      wallSpanH * 0.5,
      this.innerD * 0.5 + fbHalfT * 2,
      this.innerW * 0.5 + sideHalfT,
      wallCenterY,
      0,
      0.95,
      0.0,
    );
    addPart(
      'wall_front',
      this.innerW * 0.5 + sideHalfT * 2,
      wallSpanH * 0.5,
      fbHalfT,
      0,
      wallCenterY,
      -(this.innerD * 0.5 + fbHalfT),
      0.95,
      0.0,
    );
    addPart(
      'wall_back',
      this.innerW * 0.5 + sideHalfT * 2,
      wallSpanH * 0.5,
      fbHalfT,
      0,
      wallCenterY,
      this.innerD * 0.5 + fbHalfT,
      0.95,
      0.0,
    );

    // 2b. Flush 1 mm inner cavity liners up to wallTopY (0.115 m) so Rapier's inner faces match
    //     `solidColliderSpecs` (±0.104 m x ±0.0765 m) for resting piles while leaving the taller
    //     rim/wall-top Rapier faces (0.131 m) byte-identical for external drops & near-miss trajectories.
    const linerSpanH = this.wallTopY - this.floorTopY;
    const linerCenterY = this.floorTopY + linerSpanH * 0.5;
    const linerHalfX = (this.innerW * 0.5 - this.interiorBounds.innerHalfX) * 0.5;
    const linerHalfZ = (this.innerD * 0.5 - this.interiorBounds.innerHalfZ) * 0.5;
    if (linerHalfX > 1e-5) {
      const linerCenterX = this.interiorBounds.innerHalfX + linerHalfX;
      addPart('liner_left', linerHalfX, linerSpanH * 0.5, this.innerD * 0.5, -linerCenterX, linerCenterY, 0, 0.95, 0.0);
      addPart('liner_right', linerHalfX, linerSpanH * 0.5, this.innerD * 0.5, linerCenterX, linerCenterY, 0, 0.95, 0.0);
    }
    if (linerHalfZ > 1e-5) {
      const linerCenterZ = this.interiorBounds.innerHalfZ + linerHalfZ;
      addPart('liner_front', this.innerW * 0.5, linerSpanH * 0.5, linerHalfZ, 0, linerCenterY, -linerCenterZ, 0.95, 0.0);
      addPart('liner_back', this.innerW * 0.5, linerSpanH * 0.5, linerHalfZ, 0, linerCenterY, linerCenterZ, 0.95, 0.0);
    }

    // 3. Angled top funnel lips to guide slightly off-center dropped berries smoothly inward
    const funnelTilt = 0.54;
    const funnelY = this.wallTopY + 0.012;
    addPart(
      'funnel_front',
      this.innerW * 0.5 + 0.02,
      0.006,
      0.011,
      0,
      funnelY,
      -(this.innerD * 0.5 + 0.011),
      0.42,
      0.0,
      [funnelTilt, 0, 0],
    );
    addPart(
      'funnel_back',
      this.innerW * 0.5 + 0.02,
      0.006,
      0.011,
      0,
      funnelY,
      this.innerD * 0.5 + 0.011,
      0.42,
      0.0,
      [-funnelTilt, 0, 0],
    );
    addPart(
      'funnel_left',
      0.011,
      0.006,
      this.innerD * 0.5 + 0.02,
      -(this.innerW * 0.5 + 0.011),
      funnelY,
      0,
      0.42,
      0.0,
      [0, 0, -funnelTilt],
    );
    addPart(
      'funnel_right',
      0.011,
      0.006,
      this.innerD * 0.5 + 0.02,
      this.innerW * 0.5 + 0.011,
      funnelY,
      0,
      0.42,
      0.0,
      [0, 0, funnelTilt],
    );
  }

  /**
   * Syncs visual group, carrier-frame delta transform, and Rapier kinematic body
   * to the mobile platform's rear bin mount.
   * `retarget` re-poses the bin within the SAME step (collision-guard revert / swept sampling):
   * the carrier delta stays measured from the pose at the start of the step.
   */
  public syncWorldTransform(pose: WorldPose, instant = false, dt = 1 / 60, retarget = false): void {
    this.ensurePhysics();

    if (this.hasInitializedPose && !instant && !retarget) {
      this.prevWorldMatrix.copy(this.group.matrixWorld);
      this.prevInvWorldMatrix.copy(this.invWorldMatrix);
      this.prevPos.copy(this.group.position);
      this.prevQuat.copy(this.group.quaternion);
    }

    this.group.position.copy(pose.position);
    this.group.quaternion.copy(pose.quaternion);
    if (retarget) {
      // Collider/containment math reads only the group matrix; the renderer re-syncs the visual children
      this.group.updateWorldMatrix(true, false);
    } else {
      this.group.updateMatrixWorld(true);
    }
    this.invWorldMatrix.copy(this.group.matrixWorld).invert();

    this.frameDelta.binWorldPos.copy(pose.position);
    this.frameDelta.binWorldQuat.copy(pose.quaternion);

    if (this.hasInitializedPose && !instant) {
      this.frameDelta.deltaMatrix.multiplyMatrices(this.group.matrixWorld, this.prevInvWorldMatrix);
      this.frameDelta.deltaPos.subVectors(pose.position, this.prevPos);
      this.tmpPrevQuatInv.copy(this.prevQuat).invert();
      this.frameDelta.deltaQuat.copy(pose.quaternion).multiply(this.tmpPrevQuatInv).normalize();

      const safeDt = Math.max(dt, 1e-3);
      this.frameDelta.linearVelocity.copy(this.frameDelta.deltaPos).divideScalar(safeDt);

      const posSq = this.frameDelta.deltaPos.lengthSq();
      const rotDelta = Math.abs(1.0 - Math.abs(this.frameDelta.deltaQuat.w));
      this.frameDelta.moved = posSq > 1e-10 || rotDelta > 1e-8;
    } else {
      this.frameDelta.deltaMatrix.identity();
      this.frameDelta.deltaPos.set(0, 0, 0);
      this.frameDelta.deltaQuat.identity();
      this.frameDelta.linearVelocity.set(0, 0, 0);
      this.frameDelta.moved = false;
      this.prevWorldMatrix.copy(this.group.matrixWorld);
      this.prevInvWorldMatrix.copy(this.invWorldMatrix);
      this.prevPos.copy(pose.position);
      this.prevQuat.copy(pose.quaternion);
      this.hasInitializedPose = true;
    }

    if (this.rigidBody) {
      // Reused scratch objects (Rapier copies the values): zero allocation per sync
      const t = this.tmpKinTranslation;
      t.x = pose.position.x;
      t.y = pose.position.y;
      t.z = pose.position.z;
      const r = this.tmpKinRotation;
      r.x = pose.quaternion.x;
      r.y = pose.quaternion.y;
      r.z = pose.quaternion.z;
      r.w = pose.quaternion.w;
      // Lockstep pose sync with carrier-carried binned berries: avoids 2x kinematic-velocity sweep
      // on multi-substep frames (60 Hz) and eliminates Rapier lag on 0-substep frames (144 Hz).
      this.rigidBody.setTranslation(t, true);
      this.rigidBody.setRotation(r, true);
      this.rigidBody.setNextKinematicTranslation(t);
      this.rigidBody.setNextKinematicRotation(r);
    }
  }

  public getInteriorBounds(): BinInteriorBounds {
    return this.interiorBounds;
  }

  public getFrameDelta(out?: BinFrameDelta): BinFrameDelta {
    if (!out) return this.frameDelta;
    out.moved = this.frameDelta.moved;
    out.deltaMatrix.copy(this.frameDelta.deltaMatrix);
    out.deltaPos.copy(this.frameDelta.deltaPos);
    out.deltaQuat.copy(this.frameDelta.deltaQuat);
    out.linearVelocity.copy(this.frameDelta.linearVelocity);
    out.binWorldPos.copy(this.frameDelta.binWorldPos);
    out.binWorldQuat.copy(this.frameDelta.binWorldQuat);
    return out;
  }

  public advectBinnedPoint(
    worldPos: THREE.Vector3,
    out = new THREE.Vector3(),
    berryRadius = 0.011,
  ): THREE.Vector3 {
    out.copy(worldPos);
    if (this.frameDelta.moved) {
      out.applyMatrix4(this.frameDelta.deltaMatrix);
    }
    return this.clampPointInsideBin(out, berryRadius, out);
  }

  public clampPointInsideBin(
    worldPos: THREE.Vector3,
    berryRadius = 0.011,
    out = new THREE.Vector3(),
  ): THREE.Vector3 {
    this.tmpLocal.copy(worldPos).applyMatrix4(this.invWorldMatrix);
    const maxX = Math.max(0.01, this.innerW * 0.5 - berryRadius - 0.002);
    const maxZ = Math.max(0.01, this.innerD * 0.5 - berryRadius - 0.002);
    const minY = this.floorTopY + berryRadius * 0.85;
    const maxY = this.wallTopY - berryRadius * 0.5;

    this.tmpLocal.x = THREE.MathUtils.clamp(this.tmpLocal.x, -maxX, maxX);
    this.tmpLocal.z = THREE.MathUtils.clamp(this.tmpLocal.z, -maxZ, maxZ);
    this.tmpLocal.y = THREE.MathUtils.clamp(this.tmpLocal.y, minY, maxY);

    return out.copy(this.tmpLocal).applyMatrix4(this.group.matrixWorld);
  }

  /**
   * Safe drop hover target centered cleanly above the HarvestBin opening.
   * Local Y = wallTopY + 0.080 = 0.195 m (62.5 mm above the 0.1325 m flared rim top):
   * - AgriPup-Q12 (bodyHeight 0.360): rim top = 0.5175 m, drop target Y = 0.5800 m
   * - LeRover-4WD (bodyHeight 0.340): rim top = 0.4975 m, drop target Y = 0.5600 m
   * Guarantees the lowest Amazing Hand fingertip at pitch = -0.55 clears the rim by
   * >= 3.58 cm in `open` (-26.4 mm rel EE) and >= 3.90 cm in `harvest_cup` (-23.2 mm rel EE).
   */
  public getDropTargetWorldPos(out = new THREE.Vector3()): THREE.Vector3 {
    out.set(0, this.wallTopY + 0.080, 0);
    return out.applyMatrix4(this.group.matrixWorld);
  }

  /** World-space Y height of the highest visible HarvestBin rim edge. */
  public getRimTopWorldY(): number {
    this.tmpWorldCenter.set(0, this.rimTopLocalY, 0).applyMatrix4(this.group.matrixWorld);
    return this.tmpWorldCenter.y;
  }

  /**
   * Appends accurate zero-allocation world-space solid collision primitives into `out`:
   * 9 rigid hollow HarvestBin OBBs (floor + 4 walls + 4 top rim bars, all `rigid: true`)
   * plus 1 non-rigid foliage guard OBB (`rigid: false`) for plant leaf parting.
   */
  public appendSolidColliders(out: SolidCollisionPrimitive[]): void {
    if (!this.physicsEnabled) return;
    const mat = this.group.matrixWorld;
    this.group.getWorldQuaternion(this.tmpWorldQuat);
    const qx = this.tmpWorldQuat.x;
    const qy = this.tmpWorldQuat.y;
    const qz = this.tmpWorldQuat.z;
    const qw = this.tmpWorldQuat.w;

    for (let i = 0; i < this.solidColliderSpecs.length; i++) {
      const entry = this.solidColliderSpecs[i];
      const lc = entry.localCenter;
      this.tmpWorldCenter.set(lc[0], lc[1], lc[2]).applyMatrix4(mat);
      const p = entry.prim;
      const c = p.center!;
      c[0] = this.tmpWorldCenter.x;
      c[1] = this.tmpWorldCenter.y;
      c[2] = this.tmpWorldCenter.z;
      const q = p.quat!;
      q[0] = qx;
      q[1] = qy;
      q[2] = qz;
      q[3] = qw;
      out.push(p);
    }
  }

  public containsBerry(worldPos: THREE.Vector3 | Vec3Tuple): boolean {
    if (Array.isArray(worldPos)) {
      this.tmpLocal.set(worldPos[0], worldPos[1], worldPos[2]);
    } else {
      this.tmpLocal.copy(worldPos);
    }
    this.tmpLocal.applyMatrix4(this.invWorldMatrix);

    const halfX = this.innerW * 0.5 + 0.006;
    const halfZ = this.innerD * 0.5 + 0.006;
    return (
      Math.abs(this.tmpLocal.x) <= halfX &&
      Math.abs(this.tmpLocal.z) <= halfZ &&
      this.tmpLocal.y >= this.floorTopY - 0.014 &&
      this.tmpLocal.y <= this.wallTopY + 0.020
    );
  }

  public registerBinnedBerry(berryId: string): void {
    this.binnedBerryIds.add(berryId);
  }

  public unregisterBinnedBerry(berryId: string): void {
    this.binnedBerryIds.delete(berryId);
  }

  public getBinnedBerryIds(): string[] {
    return Array.from(this.binnedBerryIds);
  }

  public get binnedCount(): number {
    return this.binnedBerryIds.size;
  }

  public clearBinnedBerries(): void {
    this.binnedBerryIds.clear();
  }

  /** Enables or disables all Rapier3D bin rigid-body and compound wall/floor colliders. */
  public setPhysicsEnabled(enabled: boolean): void {
    this.physicsEnabled = enabled;
    if (this.rigidBody) {
      this.rigidBody.setEnabled(enabled);
    }
    for (const col of this.colliders) {
      col.setEnabled(enabled);
    }
  }

  public dispose(): void {
    if (this.physicsWorld.ready) {
      for (const c of this.colliders) {
        this.physicsWorld.unregisterColliderTag(c.handle);
      }
      if (this.rigidBody) {
        this.physicsWorld.removeRigidBody(this.rigidBody);
      }
    }
    this.colliders = [];
    this.rigidBody = null;

    for (const g of this.geometries) g.dispose();
    for (const m of this.materials) m.dispose();
    this.geometries.length = 0;
    this.materials.length = 0;
  }
}
