import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  type BerryInfo,
  type FingerContactFeedback,
  type IPhysicsWorld,
  type SolidCollisionPrimitive,
  type Vec3Tuple,
  type WorldPose,
} from '../types/sim';

export const FOCUS_LAB_BG_HEX = 0x1b2128;
export const FOCUS_ARM_MOUNT_POS: Vec3Tuple = [0.0, 0.36, 0.0];
export const FOCUS_CATCH_TRAY_POS: Vec3Tuple = [0.0, 0.36, 0.16];
export const FOCUS_CATCH_TRAY_DROP_POS: Vec3Tuple = [0.0, 0.475, 0.16];

// Catch tray interior dimensions (meters)
const TRAY_W = 0.22; // X width
const TRAY_D = 0.16; // Z depth
const TRAY_WALL_H = 0.052;
const TRAY_WALL_T = 0.008;
const TRAY_FLOOR_Y = 0.354; // Top of soft EVA foam floor pad

const EMPTY_SOLID_PRIMS: SolidCollisionPrimitive[] = [];

interface PooledCapsuleVisual {
  root: THREE.Group;
  cyl: THREE.Mesh;
  capA: THREE.Mesh;
  capB: THREE.Mesh;
  mat: THREE.MeshBasicMaterial;
}

interface PooledBoxVisual {
  lines: THREE.LineSegments;
  mat: THREE.LineBasicMaterial;
}

interface PooledBerryVisual {
  mesh: THREE.Mesh;
  mat: THREE.MeshBasicMaterial;
}

interface PooledArrowVisual {
  root: THREE.Group;
  dot: THREE.Mesh;
  shaft: THREE.Mesh;
  head: THREE.Mesh;
  mat: THREE.MeshBasicMaterial;
}

const ROLE_COLORS: Record<SolidCollisionPrimitive['role'], { color: number; opacity: number }> = {
  finger_pad: { color: 0x22d3ee, opacity: 0.88 },
  palm: { color: 0x14b8a6, opacity: 0.72 },
  wrist_cam: { color: 0x818cf8, opacity: 0.68 },
  arm: { color: 0x94a3b8, opacity: 0.45 },
  bin: { color: 0xf59e0b, opacity: 0.55 },
  base: { color: 0x64748b, opacity: 0.40 },
  wire: { color: 0x64748b, opacity: 0.40 },
  ground: { color: 0x475569, opacity: 0.25 },
  post: { color: 0xd97706, opacity: 0.50 },
  pot: { color: 0xa16207, opacity: 0.55 },
};

/**
 * Lightweight, distraction-free Physics Focus Lab studio + real-time PhysicsDebugOverlay.
 *
 * - Matte dark-slate lab background (#1b2128), soft neutral 3-point studio lighting,
 *   procedural studio softbox PMREM, and subtle 10 cm calibration grid floor at y = 0.
 * - Machined aluminum CNC pedestal mounting the SO-101 arm cleanly at [0, 0.36, 0]
 *   plus a low-profile dark catch tray with thin Rapier3D walls at [0, 0.36, 0.16].
 * - Zero-allocation pooled PhysicsDebugOverlay rendering SolidCollisionPrimitives,
 *   berry soft-body strain spheres + pedicel vectors, and live contact force arrows.
 */
export class FocusLabScene {
  public readonly group = new THREE.Group();
  public readonly debugGroup = new THREE.Group();

  private readonly physics: IPhysicsWorld;
  private active = false;
  private debugVisible = false;

  // Studio lights & PMREM
  private readonly keyLight: THREE.DirectionalLight;
  private readonly fillLight: THREE.DirectionalLight;
  private readonly rimLight: THREE.DirectionalLight;
  private readonly hemiLight: THREE.HemisphereLight;
  private studioEnvRT: THREE.WebGLRenderTarget | null = null;
  private savedOrchardBg: THREE.Color | THREE.Texture | THREE.CubeTexture | null = null;
  private savedOrchardEnv: THREE.Texture | null = null;
  private savedOrchardFog: THREE.Fog | THREE.FogExp2 | null = null;
  private hasSavedOrchardState = false;

  // Rapier3D catch-tray & studio ground static bodies (only mounted while active === true!)
  private trayBody: RAPIER.RigidBody | null = null;
  private trayColliders: RAPIER.Collider[] = [];
  private floorBody: RAPIER.RigidBody | null = null;
  private floorCollider: RAPIER.Collider | null = null;

  // Pre-built static rigid solid colliders for Focus Lab (zero per-frame allocations)
  private readonly staticSolidColliders: SolidCollisionPrimitive[] = [
    // Catch tray bottom floor (top flush with EVA liner at TRAY_FLOOR_Y + 0.003 = 0.357 m)
    {
      id: 'focus-tray-floor',
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: [FOCUS_CATCH_TRAY_POS[0], TRAY_FLOOR_Y + 0.003 - 0.006, FOCUS_CATCH_TRAY_POS[2]],
      halfExtents: [TRAY_W * 0.5, 0.006, TRAY_D * 0.5],
      quat: [0, 0, 0, 1],
    },
    // Catch tray 4 perimeter walls (exact visible rim top at TRAY_FLOOR_Y + TRAY_WALL_H = 0.406 m)
    {
      id: 'focus-tray-wall-front',
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: [
        FOCUS_CATCH_TRAY_POS[0],
        TRAY_FLOOR_Y + TRAY_WALL_H * 0.5,
        FOCUS_CATCH_TRAY_POS[2] - TRAY_D * 0.5 + TRAY_WALL_T * 0.5,
      ],
      halfExtents: [TRAY_W * 0.5, TRAY_WALL_H * 0.5, TRAY_WALL_T * 0.5],
      quat: [0, 0, 0, 1],
    },
    {
      id: 'focus-tray-wall-back',
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: [
        FOCUS_CATCH_TRAY_POS[0],
        TRAY_FLOOR_Y + TRAY_WALL_H * 0.5,
        FOCUS_CATCH_TRAY_POS[2] + TRAY_D * 0.5 - TRAY_WALL_T * 0.5,
      ],
      halfExtents: [TRAY_W * 0.5, TRAY_WALL_H * 0.5, TRAY_WALL_T * 0.5],
      quat: [0, 0, 0, 1],
    },
    {
      id: 'focus-tray-wall-left',
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: [
        FOCUS_CATCH_TRAY_POS[0] - TRAY_W * 0.5 + TRAY_WALL_T * 0.5,
        TRAY_FLOOR_Y + TRAY_WALL_H * 0.5,
        FOCUS_CATCH_TRAY_POS[2],
      ],
      halfExtents: [TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, TRAY_D * 0.5],
      quat: [0, 0, 0, 1],
    },
    {
      id: 'focus-tray-wall-right',
      kind: 'box',
      role: 'bin',
      rigid: true,
      center: [
        FOCUS_CATCH_TRAY_POS[0] + TRAY_W * 0.5 - TRAY_WALL_T * 0.5,
        TRAY_FLOOR_Y + TRAY_WALL_H * 0.5,
        FOCUS_CATCH_TRAY_POS[2],
      ],
      halfExtents: [TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, TRAY_D * 0.5],
      quat: [0, 0, 0, 1],
    },
    // Machined aluminum arm pedestal: base flange, column, CNC top plate (top at y = 0.360) & tray strut
    {
      id: 'focus-pedestal-base',
      kind: 'box',
      role: 'base',
      rigid: true,
      center: [0, 0.011, 0],
      halfExtents: [0.105, 0.011, 0.105],
      quat: [0, 0, 0, 1],
    },
    {
      id: 'focus-pedestal-column',
      kind: 'capsule',
      role: 'base',
      rigid: true,
      a: [0, 0.04, 0],
      b: [0, 0.31, 0],
      radius: 0.048,
    },
    {
      id: 'focus-pedestal-plate',
      kind: 'box',
      role: 'base',
      rigid: true,
      center: [0, 0.35, 0],
      halfExtents: [0.066, 0.01, 0.066],
      quat: [0, 0, 0, 1],
    },
    {
      id: 'focus-pedestal-strut',
      kind: 'box',
      role: 'base',
      rigid: true,
      center: [0, 0.338, 0.085],
      halfExtents: [0.018, 0.008, 0.082],
      quat: [0, 0, 0, 1],
    },
    // Focus Lab plant pot rooted at [0.42, 0..0.152, -0.04] matching RaspberryPlant.ts lab pot + rim
    {
      id: 'focus-plant-pot',
      kind: 'box',
      role: 'pot',
      rigid: true,
      center: [0.42, 0.076, -0.04],
      halfExtents: [0.095, 0.076, 0.095],
      quat: [0, 0, 0, 1],
    },
    // Matte studio calibration floor plane at y = 0
    {
      id: 'focus-studio-ground',
      kind: 'box',
      role: 'ground',
      rigid: true,
      center: [0, -0.05, 0],
      halfExtents: [4.0, 0.05, 4.0],
      quat: [0, 0, 0, 1],
    },
  ];

  // Shared disposable geometries/materials for studio hardware
  private readonly ownedGeometries: THREE.BufferGeometry[] = [];
  private readonly ownedMaterials: THREE.Material[] = [];

  // Shared debug geometries & object pools (zero per-frame GC)
  private readonly dbgCylGeo = new THREE.CylinderGeometry(1, 1, 1, 10, 1, true);
  private readonly dbgCapGeo = new THREE.SphereGeometry(1, 10, 6);
  private readonly dbgBoxEdgesGeo = new THREE.EdgesGeometry(new THREE.BoxGeometry(2, 2, 2));
  private readonly dbgBerryGeo = new THREE.IcosahedronGeometry(1, 1);
  private readonly dbgDotGeo = new THREE.SphereGeometry(0.0026, 8, 6);
  private readonly dbgShaftGeo = new THREE.CylinderGeometry(0.0012, 0.0012, 1, 6);
  private readonly dbgHeadGeo = new THREE.ConeGeometry(0.0038, 0.011, 8);

  private readonly capsulePool: PooledCapsuleVisual[] = [];
  private readonly boxPool: PooledBoxVisual[] = [];
  private readonly berryPool: PooledBerryVisual[] = [];
  private readonly arrowPool: PooledArrowVisual[] = [];

  // Dynamic line-segments buffer for attached berry pedicel / receptacle offset vectors
  private readonly pedicelLineCapacity = 64;
  private readonly pedicelLinePositions: Float32Array;
  private readonly pedicelLineGeo: THREE.BufferGeometry;
  private readonly pedicelLineMat: THREE.LineBasicMaterial;
  private readonly pedicelLines: THREE.LineSegments;

  // Reusable scratch math objects
  private readonly _vA = new THREE.Vector3();
  private readonly _vB = new THREE.Vector3();
  private readonly _vMid = new THREE.Vector3();
  private readonly _vDir = new THREE.Vector3();
  private readonly _vUp = new THREE.Vector3(0, 1, 0);
  private readonly _qAlign = new THREE.Quaternion();

  constructor(physics: IPhysicsWorld) {
    this.physics = physics;
    this.group.name = 'focus-lab-studio';
    this.group.visible = false;

    this.debugGroup.name = 'physics-debug-overlay';
    this.debugGroup.visible = false;

    // 1. Neutral 3-point studio lighting (key + cool fill + warm rim + soft hemisphere)
    this.hemiLight = new THREE.HemisphereLight(0xdce7f5, 0x222933, 0.72);
    this.group.add(this.hemiLight);

    this.keyLight = new THREE.DirectionalLight(0xfff8f0, 2.55);
    this.keyLight.position.set(-1.15, 2.15, 1.45);
    this.keyLight.target.position.set(0.22, 0.56, -0.02);
    this.keyLight.castShadow = true;
    this.keyLight.shadow.mapSize.set(2048, 2048);
    this.keyLight.shadow.camera.near = 0.25;
    this.keyLight.shadow.camera.far = 6.0;
    this.keyLight.shadow.camera.left = -1.05;
    this.keyLight.shadow.camera.right = 1.05;
    this.keyLight.shadow.camera.top = 1.05;
    this.keyLight.shadow.camera.bottom = -1.05;
    this.keyLight.shadow.bias = -0.0004;
    this.keyLight.shadow.normalBias = 0.012;
    this.keyLight.shadow.radius = 2.4;
    this.group.add(this.keyLight, this.keyLight.target);

    this.fillLight = new THREE.DirectionalLight(0xc8dcff, 0.95);
    this.fillLight.position.set(1.55, 1.15, 1.25);
    this.fillLight.target.position.set(0.22, 0.56, -0.02);
    this.group.add(this.fillLight, this.fillLight.target);

    this.rimLight = new THREE.DirectionalLight(0xffe5c8, 1.15);
    this.rimLight.position.set(0.65, 1.35, -1.55);
    this.rimLight.target.position.set(0.22, 0.56, -0.02);
    this.group.add(this.rimLight, this.rimLight.target);

    // 2. Matte dark-slate floor & crisp 10 cm calibration grid at y = 0
    this.buildStudioFloorAndGrid();

    // 3. Machined aluminum SO-101 bench pedestal at [0, 0.36, 0] + dark catch tray at [0, 0.36, 0.16]
    this.buildPedestalAndCatchTray();

    // 4. Pre-allocate pedicel debug vector line buffer
    this.pedicelLinePositions = new Float32Array(this.pedicelLineCapacity * 2 * 3);
    this.pedicelLineGeo = new THREE.BufferGeometry();
    this.pedicelLineGeo.setAttribute(
      'position',
      new THREE.BufferAttribute(this.pedicelLinePositions, 3),
    );
    this.pedicelLineGeo.setDrawRange(0, 0);
    this.pedicelLineMat = new THREE.LineBasicMaterial({
      color: 0xa3e635,
      transparent: true,
      opacity: 0.85,
      depthTest: false,
    });
    this.pedicelLines = new THREE.LineSegments(this.pedicelLineGeo, this.pedicelLineMat);
    this.pedicelLines.frustumCulled = false;
    this.pedicelLines.renderOrder = 9;
    this.debugGroup.add(this.pedicelLines);
  }

  private trackGeo<T extends THREE.BufferGeometry>(geo: T): T {
    this.ownedGeometries.push(geo);
    return geo;
  }

  private trackMat<T extends THREE.Material>(mat: T): T {
    this.ownedMaterials.push(mat);
    return mat;
  }

  private buildStudioFloorAndGrid(): void {
    const floorGeo = this.trackGeo(new THREE.PlaneGeometry(7.0, 7.0));
    const floorMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1e252e,
        roughness: 0.90,
        metalness: 0.04,
      }),
    );
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = 0;
    floor.receiveShadow = true;
    floor.name = 'focus-lab-floor';
    this.group.add(floor);

    // Dual-resolution 10 cm minor / 50 cm major calibration grid lines at y = 0.0008
    const halfSpan = 2.5;
    const step = 0.1; // 10 cm
    const minorVerts: number[] = [];
    const majorVerts: number[] = [];

    const count = Math.round(halfSpan / step);
    for (let i = -count; i <= count; i++) {
      const coord = Number((i * step).toFixed(3));
      const target = i % 5 === 0 ? majorVerts : minorVerts;
      // Line parallel to Z
      target.push(coord, 0.0008, -halfSpan, coord, 0.0008, halfSpan);
      // Line parallel to X
      target.push(-halfSpan, 0.0008, coord, halfSpan, 0.0008, coord);
    }

    const minorGeo = this.trackGeo(new THREE.BufferGeometry());
    minorGeo.setAttribute('position', new THREE.Float32BufferAttribute(minorVerts, 3));
    const minorMat = this.trackMat(
      new THREE.LineBasicMaterial({ color: 0x293340, transparent: true, opacity: 0.75 }),
    );
    this.group.add(new THREE.LineSegments(minorGeo, minorMat));

    const majorGeo = this.trackGeo(new THREE.BufferGeometry());
    majorGeo.setAttribute('position', new THREE.Float32BufferAttribute(majorVerts, 3));
    const majorMat = this.trackMat(
      new THREE.LineBasicMaterial({ color: 0x3b495c, transparent: true, opacity: 0.85 }),
    );
    this.group.add(new THREE.LineSegments(majorGeo, majorMat));

    // Subtle 20 cm origin reference axes (+X muted red, +Z muted blue)
    const axisXGeo = this.trackGeo(new THREE.BufferGeometry());
    axisXGeo.setAttribute('position', new THREE.Float32BufferAttribute([0, 0.0014, 0, 0.22, 0.0014, 0], 3));
    const axisXMat = this.trackMat(new THREE.LineBasicMaterial({ color: 0xc25959, opacity: 0.75, transparent: true }));
    this.group.add(new THREE.Line(axisXGeo, axisXMat));

    const axisZGeo = this.trackGeo(new THREE.BufferGeometry());
    axisZGeo.setAttribute('position', new THREE.Float32BufferAttribute([0, 0.0014, 0, 0, 0.0014, 0.22], 3));
    const axisZMat = this.trackMat(new THREE.LineBasicMaterial({ color: 0x5686c9, opacity: 0.75, transparent: true }));
    this.group.add(new THREE.Line(axisZGeo, axisZMat));
  }

  private buildPedestalAndCatchTray(): void {
    const aluminumMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xb4beca,
        metalness: 0.78,
        roughness: 0.30,
      }),
    );
    const darkAnodizedMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x262e38,
        metalness: 0.55,
        roughness: 0.42,
      }),
    );
    const boltMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xd0d8e2,
        metalness: 0.88,
        roughness: 0.24,
      }),
    );
    const foamMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x181c22,
        metalness: 0.02,
        roughness: 0.96,
      }),
    );

    const pedestal = new THREE.Group();
    pedestal.name = 'focus-arm-pedestal';

    // Base flange at y = 0..0.022
    const baseFlange = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.105, 0.112, 0.022, 28)),
      darkAnodizedMat,
    );
    baseFlange.position.set(0, 0.011, 0);
    baseFlange.castShadow = true;
    baseFlange.receiveShadow = true;
    pedestal.add(baseFlange);

    // 4 socket-head mounting bolts around base flange
    const boltGeo = this.trackGeo(new THREE.CylinderGeometry(0.006, 0.006, 0.008, 12));
    for (let i = 0; i < 4; i++) {
      const ang = (i * Math.PI) / 2 + Math.PI / 4;
      const bolt = new THREE.Mesh(boltGeo, boltMat);
      bolt.position.set(Math.cos(ang) * 0.082, 0.025, Math.sin(ang) * 0.082);
      pedestal.add(bolt);
    }

    // Machined aluminum column y = 0.022..0.340
    const column = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.041, 0.045, 0.318, 24)),
      aluminumMat,
    );
    column.position.set(0, 0.181, 0);
    column.castShadow = true;
    column.receiveShadow = true;
    pedestal.add(column);

    // Lower & upper machined collar rings
    const collarGeo = this.trackGeo(new THREE.CylinderGeometry(0.054, 0.054, 0.016, 24));
    const lowerCollar = new THREE.Mesh(collarGeo, darkAnodizedMat);
    lowerCollar.position.set(0, 0.030, 0);
    const upperCollar = new THREE.Mesh(collarGeo, darkAnodizedMat);
    upperCollar.position.set(0, 0.332, 0);
    pedestal.add(lowerCollar, upperCollar);

    // Top CNC mounting plate y = 0.340..0.360 -> top surface flush at y = 0.360!
    const topPlate = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.132, 0.020, 0.132)),
      darkAnodizedMat,
    );
    topPlate.position.set(0, 0.350, 0);
    topPlate.castShadow = true;
    topPlate.receiveShadow = true;
    pedestal.add(topPlate);

    // Slim aluminum support strut extending rearward to catch tray at z = +0.16
    const strut = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.036, 0.016, 0.165)),
      aluminumMat,
    );
    strut.position.set(0, 0.338, 0.085);
    strut.castShadow = true;
    strut.receiveShadow = true;
    pedestal.add(strut);

    // Low-profile matte dark catch tray centered at [0, 0.36, 0.16]
    const trayGroup = new THREE.Group();
    trayGroup.name = 'focus-catch-tray';
    trayGroup.position.set(FOCUS_CATCH_TRAY_POS[0], TRAY_FLOOR_Y, FOCUS_CATCH_TRAY_POS[2]);

    // Bottom shell
    const trayBottom = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(TRAY_W, TRAY_WALL_T, TRAY_D)),
      darkAnodizedMat,
    );
    trayBottom.position.set(0, -TRAY_WALL_T * 0.5, 0);
    trayBottom.castShadow = true;
    trayBottom.receiveShadow = true;
    trayGroup.add(trayBottom);

    // Soft dark EVA foam liner inside bottom (high visual contrast for dropped crimson berries)
    const liner = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(TRAY_W - TRAY_WALL_T * 2.2, 0.003, TRAY_D - TRAY_WALL_T * 2.2)),
      foamMat,
    );
    liner.position.set(0, 0.0015, 0);
    liner.receiveShadow = true;
    trayGroup.add(liner);

    // 4 low-profile perimeter walls
    const frontBackGeo = this.trackGeo(new THREE.BoxGeometry(TRAY_W, TRAY_WALL_H, TRAY_WALL_T));
    const leftRightGeo = this.trackGeo(new THREE.BoxGeometry(TRAY_WALL_T, TRAY_WALL_H, TRAY_D - TRAY_WALL_T * 2));

    const wallFront = new THREE.Mesh(frontBackGeo, darkAnodizedMat);
    wallFront.position.set(0, TRAY_WALL_H * 0.5, -TRAY_D * 0.5 + TRAY_WALL_T * 0.5);
    wallFront.castShadow = true;
    wallFront.receiveShadow = true;

    const wallBack = new THREE.Mesh(frontBackGeo, darkAnodizedMat);
    wallBack.position.set(0, TRAY_WALL_H * 0.5, TRAY_D * 0.5 - TRAY_WALL_T * 0.5);
    wallBack.castShadow = true;
    wallBack.receiveShadow = true;

    const wallLeft = new THREE.Mesh(leftRightGeo, darkAnodizedMat);
    wallLeft.position.set(-TRAY_W * 0.5 + TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, 0);
    wallLeft.castShadow = true;
    wallLeft.receiveShadow = true;

    const wallRight = new THREE.Mesh(leftRightGeo, darkAnodizedMat);
    wallRight.position.set(TRAY_W * 0.5 - TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, 0);
    wallRight.castShadow = true;
    wallRight.receiveShadow = true;

    trayGroup.add(wallFront, wallBack, wallLeft, wallRight);
    pedestal.add(trayGroup);

    this.group.add(pedestal);
  }

  private ensureStudioEnvMap(renderer: THREE.WebGLRenderer): THREE.Texture {
    if (this.studioEnvRT) return this.studioEnvRT.texture;

    const pmrem = new THREE.PMREMGenerator(renderer);
    pmrem.compileEquirectangularShader();

    // Minimal neutral softbox studio scene for crisp PBR specular highlights
    const envScene = new THREE.Scene();
    envScene.background = new THREE.Color(0x1e252e);

    const boxGeo = new THREE.BoxGeometry(10, 10, 10);
    const boxMat = new THREE.MeshBasicMaterial({ color: 0x222a34, side: THREE.BackSide });
    envScene.add(new THREE.Mesh(boxGeo, boxMat));

    const softboxGeo = new THREE.PlaneGeometry(4.2, 3.2);
    const keyMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
    const keyPanel = new THREE.Mesh(softboxGeo, keyMat);
    keyPanel.position.set(-2.5, 3.4, 2.5);
    keyPanel.lookAt(0, 0, 0);

    const fillMat = new THREE.MeshBasicMaterial({ color: 0x9ec0f5 });
    const fillPanel = new THREE.Mesh(softboxGeo, fillMat);
    fillPanel.position.set(3.2, 1.8, 2.4);
    fillPanel.lookAt(0, 0, 0);

    const rimMat = new THREE.MeshBasicMaterial({ color: 0xffd9b0 });
    const rimPanel = new THREE.Mesh(softboxGeo, rimMat);
    rimPanel.position.set(1.2, 2.4, -3.5);
    rimPanel.lookAt(0, 0, 0);

    envScene.add(keyPanel, fillPanel, rimPanel);

    this.studioEnvRT = pmrem.fromScene(envScene, 0.04);

    boxGeo.dispose();
    boxMat.dispose();
    softboxGeo.dispose();
    keyMat.dispose();
    fillMat.dispose();
    rimMat.dispose();
    pmrem.dispose();

    return this.studioEnvRT.texture;
  }

  private mountCatchTrayPhysics(): void {
    if (this.trayBody || !this.physics.ready) return;
    const RAPIER = this.physics.rapier;
    const bodyDesc = RAPIER.RigidBodyDesc.fixed().setTranslation(
      FOCUS_CATCH_TRAY_POS[0],
      TRAY_FLOOR_Y,
      FOCUS_CATCH_TRAY_POS[2],
    );
    const body = this.physics.world.createRigidBody(bodyDesc);
    this.trayBody = body;

    const makeWall = (
      hx: number,
      hy: number,
      hz: number,
      tx: number,
      ty: number,
      tz: number,
      subId: string,
    ) => {
      const desc = RAPIER.ColliderDesc.cuboid(hx, hy, hz)
        .setTranslation(tx, ty, tz)
        .setCollisionGroups(DefaultCollisionMasks.harvestBin)
        .setFriction(0.92)
        .setRestitution(0.03);
      const col = this.physics.world.createCollider(desc, body);
      this.physics.registerColliderTag(col.handle, {
        kind: 'harvest_bin',
        id: 'focus-catch-tray',
        subId,
      });
      this.trayColliders.push(col);
    };

    // Floor aligned flush with visible EVA foam liner top (TRAY_FLOOR_Y + 0.003 = 0.357 m, 24 mm thick to prevent tunneling)
    makeWall(TRAY_W * 0.5, 0.012, TRAY_D * 0.5, 0, 0.003 - 0.012, 0, 'floor');
    makeWall(TRAY_W * 0.5, TRAY_WALL_H * 0.5, TRAY_WALL_T * 0.5, 0, TRAY_WALL_H * 0.5, -TRAY_D * 0.5 + TRAY_WALL_T * 0.5, 'front');
    makeWall(TRAY_W * 0.5, TRAY_WALL_H * 0.5, TRAY_WALL_T * 0.5, 0, TRAY_WALL_H * 0.5, TRAY_D * 0.5 - TRAY_WALL_T * 0.5, 'back');
    makeWall(TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, TRAY_D * 0.5, -TRAY_W * 0.5 + TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, 0, 'left');
    makeWall(TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, TRAY_D * 0.5, TRAY_W * 0.5 - TRAY_WALL_T * 0.5, TRAY_WALL_H * 0.5, 0, 'right');

    // Clean y = 0 studio calibration-floor collider (so berries dropped outside tray land cleanly on y = 0)
    if (!this.floorBody) {
      const fBodyDesc = RAPIER.RigidBodyDesc.fixed().setTranslation(0, -0.05, 0);
      this.floorBody = this.physics.world.createRigidBody(fBodyDesc);
      const fColDesc = RAPIER.ColliderDesc.cuboid(4.0, 0.05, 4.0)
        .setCollisionGroups(DefaultCollisionMasks.terrain)
        .setFriction(0.88)
        .setRestitution(0.05);
      this.floorCollider = this.physics.world.createCollider(fColDesc, this.floorBody);
      this.physics.registerColliderTag(this.floorCollider.handle, {
        kind: 'terrain',
        id: 'focus-lab-floor',
      });
    }
  }

  private unmountCatchTrayPhysics(): void {
    for (const col of this.trayColliders) {
      this.physics.removeCollider(col);
    }
    this.trayColliders = [];
    if (this.trayBody) {
      this.physics.removeRigidBody(this.trayBody);
      this.trayBody = null;
    }
    if (this.floorCollider) {
      this.physics.removeCollider(this.floorCollider);
      this.floorCollider = null;
    }
    if (this.floorBody) {
      this.physics.removeRigidBody(this.floorBody);
      this.floorBody = null;
    }
  }

  public setActive(active: boolean, renderer: THREE.WebGLRenderer, scene: THREE.Scene): void {
    if (this.active === active) {
      if (active) {
        this.mountCatchTrayPhysics();
      }
      return;
    }
    this.active = active;
    this.group.visible = active;

    if (active) {
      if (!this.hasSavedOrchardState) {
        this.savedOrchardBg = scene.background;
        this.savedOrchardEnv = scene.environment;
        this.savedOrchardFog = scene.fog;
        this.hasSavedOrchardState = true;
      }
      scene.background = new THREE.Color(FOCUS_LAB_BG_HEX);
      scene.fog = null;
      scene.environment = this.ensureStudioEnvMap(renderer);
      this.mountCatchTrayPhysics();
    } else {
      this.unmountCatchTrayPhysics();
      if (this.hasSavedOrchardState) {
        scene.background = this.savedOrchardBg;
        scene.environment = this.savedOrchardEnv;
        scene.fog = this.savedOrchardFog;
        this.hasSavedOrchardState = false;
      }
    }
  }

  public isActive(): boolean {
    return this.active;
  }

  public setDebugVisible(visible: boolean): void {
    this.debugVisible = visible;
    this.debugGroup.visible = visible;
  }

  public getArmMountTransform(out?: WorldPose): WorldPose {
    const pose: WorldPose = out ?? {
      position: new THREE.Vector3(),
      quaternion: new THREE.Quaternion(),
    };
    pose.position.set(FOCUS_ARM_MOUNT_POS[0], FOCUS_ARM_MOUNT_POS[1], FOCUS_ARM_MOUNT_POS[2]);
    pose.quaternion.identity();
    return pose;
  }

  public getCatchTrayDropTargetWorldPos(out?: THREE.Vector3): THREE.Vector3 {
    const v = out ?? new THREE.Vector3();
    v.set(FOCUS_CATCH_TRAY_DROP_POS[0], FOCUS_CATCH_TRAY_DROP_POS[1], FOCUS_CATCH_TRAY_DROP_POS[2]);
    return v;
  }

  public containsBerryInCatchTray(worldPos: THREE.Vector3 | Vec3Tuple): boolean {
    const x = Array.isArray(worldPos) ? worldPos[0] : worldPos.x;
    const y = Array.isArray(worldPos) ? worldPos[1] : worldPos.y;
    const z = Array.isArray(worldPos) ? worldPos[2] : worldPos.z;
    const halfX = TRAY_W * 0.5 - TRAY_WALL_T;
    const halfZ = TRAY_D * 0.5 - TRAY_WALL_T;
    return (
      Math.abs(x - FOCUS_CATCH_TRAY_POS[0]) <= halfX &&
      Math.abs(z - FOCUS_CATCH_TRAY_POS[2]) <= halfZ &&
      y >= TRAY_FLOOR_Y - 0.004 &&
      y <= TRAY_FLOOR_Y + TRAY_WALL_H - 0.004
    );
  }

  public getStudioLightDir(out?: THREE.Vector3): THREE.Vector3 {
    const v = out ?? new THREE.Vector3();
    return v.copy(this.keyLight.position).sub(this.keyLight.target.position).normalize();
  }

  public getSolidColliders(): SolidCollisionPrimitive[] {
    return this.active ? this.staticSolidColliders : EMPTY_SOLID_PRIMS;
  }

  // ============================================================================
  // Pooled PhysicsDebugOverlay (Colliders + Berry Strain Spheres + Force Vectors)
  // ============================================================================

  private acquireCapsule(index: number): PooledCapsuleVisual {
    if (index < this.capsulePool.length) return this.capsulePool[index];
    const mat = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      wireframe: true,
      transparent: true,
      opacity: 0.8,
      depthTest: true,
    });
    const root = new THREE.Group();
    const cyl = new THREE.Mesh(this.dbgCylGeo, mat);
    const capA = new THREE.Mesh(this.dbgCapGeo, mat);
    const capB = new THREE.Mesh(this.dbgCapGeo, mat);
    root.add(cyl, capA, capB);
    this.debugGroup.add(root);
    const item: PooledCapsuleVisual = { root, cyl, capA, capB, mat };
    this.capsulePool.push(item);
    return item;
  }

  private acquireBox(index: number): PooledBoxVisual {
    if (index < this.boxPool.length) return this.boxPool[index];
    const mat = new THREE.LineBasicMaterial({
      color: 0xf59e0b,
      transparent: true,
      opacity: 0.65,
    });
    const lines = new THREE.LineSegments(this.dbgBoxEdgesGeo, mat);
    this.debugGroup.add(lines);
    const item: PooledBoxVisual = { lines, mat };
    this.boxPool.push(item);
    return item;
  }

  private acquireBerry(index: number): PooledBerryVisual {
    if (index < this.berryPool.length) return this.berryPool[index];
    const mat = new THREE.MeshBasicMaterial({
      color: 0x22c55e,
      wireframe: true,
      transparent: true,
      opacity: 0.72,
      depthTest: true,
    });
    const mesh = new THREE.Mesh(this.dbgBerryGeo, mat);
    this.debugGroup.add(mesh);
    const item: PooledBerryVisual = { mesh, mat };
    this.berryPool.push(item);
    return item;
  }

  private acquireArrow(index: number): PooledArrowVisual {
    if (index < this.arrowPool.length) return this.arrowPool[index];
    const mat = new THREE.MeshBasicMaterial({
      color: 0xf97316,
      transparent: true,
      opacity: 0.95,
      depthTest: false,
    });
    const root = new THREE.Group();
    const dot = new THREE.Mesh(this.dbgDotGeo, mat);
    const shaft = new THREE.Mesh(this.dbgShaftGeo, mat);
    const head = new THREE.Mesh(this.dbgHeadGeo, mat);
    dot.renderOrder = 11;
    shaft.renderOrder = 11;
    head.renderOrder = 11;
    root.add(dot, shaft, head);
    this.debugGroup.add(root);
    const item: PooledArrowVisual = { root, dot, shaft, head, mat };
    this.arrowPool.push(item);
    return item;
  }

  public updateDebugOverlay(
    obstacles: SolidCollisionPrimitive[],
    berries: BerryInfo[],
    feedback: FingerContactFeedback | null,
  ): void {
    if (!this.debugVisible) return;

    let capIdx = 0;
    let boxIdx = 0;

    for (let i = 0; i < obstacles.length; i++) {
      const obs = obstacles[i];
      if (obs.role === 'ground') continue;
      const style = ROLE_COLORS[obs.role] ?? ROLE_COLORS.arm;
      if (obs.kind === 'capsule' && obs.a && obs.b && obs.radius !== undefined) {
        const item = this.acquireCapsule(capIdx++);
        item.root.visible = true;
        item.mat.color.setHex(style.color);
        item.mat.opacity = style.opacity;

        this._vA.set(obs.a[0], obs.a[1], obs.a[2]);
        this._vB.set(obs.b[0], obs.b[1], obs.b[2]);
        this._vMid.copy(this._vA).add(this._vB).multiplyScalar(0.5);
        this._vDir.copy(this._vB).sub(this._vA);
        const segLen = this._vDir.length();
        const r = Math.max(0.002, obs.radius);

        item.root.position.copy(this._vMid);
        if (segLen > 1e-5) {
          this._vDir.divideScalar(segLen);
          this._qAlign.setFromUnitVectors(this._vUp, this._vDir);
          item.root.quaternion.copy(this._qAlign);
          item.cyl.visible = true;
          item.cyl.scale.set(r, segLen, r);
          item.capA.position.set(0, -segLen * 0.5, 0);
          item.capB.position.set(0, segLen * 0.5, 0);
          item.capB.visible = true;
        } else {
          item.root.quaternion.identity();
          item.cyl.visible = false;
          item.capA.position.set(0, 0, 0);
          item.capB.visible = false;
        }
        item.capA.scale.setScalar(r);
        item.capB.scale.setScalar(r);
      } else if (obs.kind === 'box' && obs.center && obs.halfExtents) {
        const item = this.acquireBox(boxIdx++);
        item.lines.visible = true;
        item.mat.color.setHex(style.color);
        item.mat.opacity = style.opacity;
        item.lines.position.set(obs.center[0], obs.center[1], obs.center[2]);
        if (obs.quat) {
          item.lines.quaternion.set(obs.quat[0], obs.quat[1], obs.quat[2], obs.quat[3]);
        } else {
          item.lines.quaternion.identity();
        }
        item.lines.scale.set(obs.halfExtents[0], obs.halfExtents[1], obs.halfExtents[2]);
      }
    }

    for (let i = capIdx; i < this.capsulePool.length; i++) {
      this.capsulePool[i].root.visible = false;
    }
    for (let i = boxIdx; i < this.boxPool.length; i++) {
      this.boxPool[i].lines.visible = false;
    }

    // Berry soft-body spheres (green -> amber -> red by live strain) + attached pedicel vectors
    let berryIdx = 0;
    let pedicelSegs = 0;
    for (let i = 0; i < berries.length; i++) {
      const b = berries[i];
      const item = this.acquireBerry(berryIdx++);
      item.mesh.visible = true;
      item.mesh.position.set(b.worldPos[0], b.worldPos[1], b.worldPos[2]);
      const radius = 0.0118;
      item.mesh.scale.setScalar(radius);

      const strain = Math.max(b.elasticStrain ?? 0, b.plasticStrain ?? 0, b.bruiseLevel * 0.65);
      if (b.squished || strain >= 0.45) {
        item.mat.color.setHex(0xef4444); // vivid red
        item.mat.opacity = 0.92;
      } else if (strain >= 0.08 || (b.contactFingerCount ?? 0) > 0) {
        item.mat.color.setHex(0xf59e0b); // amber contact/strain
        item.mat.opacity = 0.85;
      } else {
        item.mat.color.setHex(0x22c55e); // pristine green
        item.mat.opacity = 0.58;
      }

      if (b.state === 'attached' && pedicelSegs < this.pedicelLineCapacity) {
        const off = pedicelSegs * 6;
        this.pedicelLinePositions[off] = b.receptacleWorldPos[0];
        this.pedicelLinePositions[off + 1] = b.receptacleWorldPos[1];
        this.pedicelLinePositions[off + 2] = b.receptacleWorldPos[2];
        this.pedicelLinePositions[off + 3] = b.worldPos[0];
        this.pedicelLinePositions[off + 4] = b.worldPos[1];
        this.pedicelLinePositions[off + 5] = b.worldPos[2];
        pedicelSegs++;
      }
    }
    for (let i = berryIdx; i < this.berryPool.length; i++) {
      this.berryPool[i].mesh.visible = false;
    }

    const posAttr = this.pedicelLineGeo.getAttribute('position') as THREE.BufferAttribute;
    posAttr.needsUpdate = true;
    this.pedicelLineGeo.setDrawRange(0, pedicelSegs * 2);

    // Live contact force vector arrows from FingerContactFeedback.debugContacts
    const contacts = feedback?.debugContacts ?? [];
    let arrowIdx = 0;
    for (let i = 0; i < contacts.length; i++) {
      const c = contacts[i];
      if (!Number.isFinite(c.forceN) || c.forceN < 0.005) continue;
      const item = this.acquireArrow(arrowIdx++);
      item.root.visible = true;
      item.root.position.set(c.pos[0], c.pos[1], c.pos[2]);

      this._vDir.set(c.normal[0], c.normal[1], c.normal[2]);
      const nLen = this._vDir.length();
      if (nLen > 1e-5) {
        this._vDir.divideScalar(nLen);
      } else {
        this._vDir.set(0, 1, 0);
      }
      this._qAlign.setFromUnitVectors(this._vUp, this._vDir);
      item.root.quaternion.copy(this._qAlign);

      const arrowLen = THREE.MathUtils.clamp(0.026 + c.forceN * 0.045, 0.026, 0.16);
      const shaftLen = Math.max(0.012, arrowLen - 0.011);
      item.shaft.scale.set(1, shaftLen, 1);
      item.shaft.position.set(0, shaftLen * 0.5, 0);
      item.head.position.set(0, shaftLen + 0.0055, 0);

      item.mat.color.setHex(c.forceN > 0.85 ? 0xf43f5e : 0xf97316);
    }
    for (let i = arrowIdx; i < this.arrowPool.length; i++) {
      this.arrowPool[i].root.visible = false;
    }
  }

  public dispose(): void {
    this.unmountCatchTrayPhysics();
    if (this.studioEnvRT) {
      this.studioEnvRT.dispose();
      this.studioEnvRT = null;
    }
    for (const g of this.ownedGeometries) g.dispose();
    for (const m of this.ownedMaterials) m.dispose();
    this.dbgCylGeo.dispose();
    this.dbgCapGeo.dispose();
    this.dbgBoxEdgesGeo.dispose();
    this.dbgBerryGeo.dispose();
    this.dbgDotGeo.dispose();
    this.dbgShaftGeo.dispose();
    this.dbgHeadGeo.dispose();
    this.pedicelLineGeo.dispose();
    this.pedicelLineMat.dispose();
    for (const c of this.capsulePool) c.mat.dispose();
    for (const b of this.boxPool) b.mat.dispose();
    for (const b of this.berryPool) b.mat.dispose();
    for (const a of this.arrowPool) a.mat.dispose();
  }
}
