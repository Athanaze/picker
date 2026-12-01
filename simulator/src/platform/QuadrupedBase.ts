import * as THREE from 'three';
import {
  SCENE_LAYOUT,
  type PlatformSpecs,
  type SolidCollisionPrimitive,
  type Vec3Tuple,
  type VelocityCommand,
  type WorldPose,
} from '../types/sim';
import type { PlatformTexturePack } from './PlatformTextures';

export const AGRIPUP_Q12_SPECS: PlatformSpecs = {
  id: 'quadruped',
  name: 'AgriPup-Q12',
  tagline: 'Compact 12-DOF Brushless QDD Field Quadruped',
  estimatedCostUsd: '$850 – $1,150 DIY',
  payloadKg: 4.0,
  massKg: 5.2,
  footprintM: [0.52, 0.30, 0.36],
  pros: [
    'Active crouch/height (0.24–0.44 m) + pitch/roll extends SO-101 berry reach',
    'Steps over mulch furrows, drip irrigation hoses & fallen canes',
    'Holonomic lateral strafing keeps arm perpendicular to berry row',
    '~40–65% cheaper and 3× lighter than Unitree Go2 Air/Pro',
  ],
  cons: [
    'Continuous holding torque draws ~45 W standing (~50 min runtime on 6S 5Ah)',
    'Higher mechanical & CAN-bus actuator complexity (12 QDD joints)',
  ],
};

/** Elevated rear-left mast camera mount framing Amazing Hand + Hero Bush + HarvestBin with minimal elbow occlusion. */
export const MAST_CAM_LOCAL_OFFSET: readonly [number, number, number] = [-0.132, 0.575, 0.072];
export const MAST_CAM_LOOK_TARGET: readonly [number, number, number] = [0.20, 0.18, -0.04];

interface LegRig {
  id: 'FL' | 'FR' | 'RL' | 'RR';
  sideSign: -1 | 1; // -1 left (-X), +1 right (+X)
  frontSign: -1 | 1; // -1 front (-Z), +1 rear (+Z)
  phaseOffset: number;
  hipSocketLocal: THREE.Vector3;
  nominalFootRoot: THREE.Vector3;
  hipAbdPivot: THREE.Group;
  hipPitchPivot: THREE.Group;
  kneePitchPivot: THREE.Group;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function createLookQuaternion(
  origin: readonly [number, number, number],
  target: readonly [number, number, number],
): THREE.Quaternion {
  const m = new THREE.Matrix4().lookAt(
    new THREE.Vector3(origin[0], origin[1], origin[2]),
    new THREE.Vector3(target[0], target[1], target[2]),
    new THREE.Vector3(0, 1, 0),
  );
  return new THREE.Quaternion().setFromRotationMatrix(m);
}

/**
 * Slew limits of the applied trot body oscillation. The trot target's own peak rates are
 * 0.0036 m * (4 pi * 3.3 Hz + 12/s blend) ~= 0.19 m/s heave and 0.007 rad * (2 pi * 3.3 Hz + 12/s) ~= 0.23 rad/s roll,
 * so these never bind while walking; they only bound how fast a guard-held oscillation re-joins the trot.
 */
const TROT_BOB_SLEW_MPS = 0.25;
const TROT_ROLL_SLEW_RADPS = 0.3;
/**
 * Max horizontal swing-paw speed (root frame). A normal swing peaks at (pi/2) * 2 * halfStep / (0.5 / f), at most
 * ~1.5 m/s at the 0.9 m/s top speed, so this only bounds late re-targets.
 */
const SWING_MAX_SPEED_MPS = 2.0;
/**
 * Swing-paw horizontal WORLD speed envelope: pi * 1.15 * v * sin(pi s) (the nominal world-frame cosine swing over a
 * stride of 2 v T per swing T, +15 %) plus this re-target allowance * sin^2(pi s), s = swing fraction. Both vanish at
 * lift-off and touchdown, so a paw never scuffs or lands sliding when its foothold is re-targeted late in the swing
 * (gait reversal, acceleration, contact halt). (Before: a reversed paw touched down still moving 8-11 mm per frame at
 * 1 mm height and slid 3.8-4.0 mm on landing, E2E-V4.)
 */
const SWING_RETARGET_SPEED_MPS = 2.0;

/**
 * Trot cycle frequency (Hz) for a body velocity (shared by the platform's gait-phase integrator and the foot
 * placement below, so a stance paw's stride exactly cancels the body motion: no skating in steady walking).
 */
export function trotFrequencyHz(vx: number, vy: number, yawRate: number): number {
  const speedMag = Math.hypot(vx, vy) + Math.abs(yawRate) * 0.25;
  return 2.0 + Math.min(1.3, speedMag * 1.5);
}

function approachValue(current: number, target: number, maxStep: number): number {
  const d = target - current;
  if (d > maxStep) return current + maxStep;
  if (d < -maxStep) return current - maxStep;
  return target;
}

/**
 * AgriPup-Q12: Photorealistic compact 12-DOF brushless QDD field quadruped.
 * Features analytical 3-DOF leg IK, brisk low-heave diagonal trotting gait (up to 0.42+ m/s),
 * active body height/pitch/roll posture control, beveled 3K carbon-fiber deck & truss-cutout
 * legs, CNC radial QDD motor housings with M3 socket bolt rings, curved braided black/orange
 * phase cable looms, and treaded farm-soil-weathered rubber paws.
 */
export class QuadrupedBase {
  public readonly rootGroup = new THREE.Group();
  public readonly bodyGroup = new THREE.Group();

  // Kinematic leg dimensions (meters)
  private readonly hipLateralOffset = 0.052;
  private readonly thighLength = 0.225;
  private readonly shinLength = 0.225;
  private readonly pawRadius = 0.022;

  // Adjustable body posture bounds
  public readonly minBodyHeight = 0.24;
  public readonly maxBodyHeight = 0.44;
  public readonly maxBodyPitch = 0.24;
  public readonly maxBodyRoll = 0.20;

  private readonly legs: LegRig[] = [];
  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly materials: THREE.Material[] = [];

  private readonly armMountNode = new THREE.Object3D();
  private readonly binMountNode = new THREE.Object3D();
  private readonly mastCamNode = new THREE.Object3D();
  private readonly frontCamNode = new THREE.Object3D();

  private gaitBlend = 0;
  /**
   * Stride velocity choosing the swing paws' footholds (= the body velocity of the last gait update). Paws never
   * jump when it changes: stance paws are planted, swing paws re-target continuously.
   */
  private strideVx = 0;
  private strideVy = 0;
  private strideYawRate = 0;
  /**
   * Applied trot body oscillation (heave m, roll rad). It tracks the gait-derived target
   * (blend * 0.0036 * sin(4 pi phase), blend * 0.007 * sin(2 pi phase)) exactly in normal walking (the slew
   * limits below are ~1.3x the trot's own peak rates, so they never bind); it lags only after the base-motion
   * guard held it to keep a touching hand/leg from being bobbed into a rigid obstacle, then re-joins the trot
   * at <= the slew limits (no jump).
   */
  private oscBob = 0;
  private oscRoll = 0;
  /**
   * Paw positions on the ground plane in the root (lane-ground, yawed) frame, x/z per leg (FL, FR, RL, RR).
   * Stance paws are integrated against the body motion so they stay fixed in the world (planted); swing paws
   * travel from lift-off to the next foothold (centred stance for the current stride) on a cosine profile.
   */
  private readonly footXZ = new Float64Array(8);
  /** Gait phase of the last leg update (stance/swing transitions are detected against it) */
  private prevGaitPhase = 0;
  private readonly tmpPlanted = new THREE.Vector2();
  /** Negated body velocity (swing landing-point prediction) */
  private readonly tmpVelInv: VelocityCommand = { vx: 0, vy: 0, yawRate: 0 };
  private physicsEnabled = true;
  private readonly tmpFootRoot = new THREE.Vector3();
  private readonly tmpFootBody = new THREE.Vector3();
  private readonly tmpBodyInvMat = new THREE.Matrix4();
  private readonly tmpBodyPos = new THREE.Vector3();
  private readonly tmpBodyQuat = new THREE.Quaternion();
  private readonly tmpBodyEuler = new THREE.Euler(0, 0, 0, 'YXZ');
  private readonly tmpScale = new THREE.Vector3(1, 1, 1);
  private readonly tmpColA = new THREE.Vector3();
  private readonly tmpColB = new THREE.Vector3();
  private readonly tmpColC = new THREE.Vector3();
  private readonly tmpColQuat = new THREE.Quaternion();
  private readonly tmpLegIK = { hipAbd: 0, hipPitch: 0, kneePitch: 0 };

  /** Pre-allocated zero-GC rigid body-space OBBs (chassis deck, nose, tail power pod, battery/compute). */
  private readonly rigidBodyBoxSpecs: ReadonlyArray<{
    localCenter: readonly [number, number, number];
    prim: SolidCollisionPrimitive;
  }>;
  private readonly rigidMastPrim: SolidCollisionPrimitive;
  private readonly rigidMastBracePrim: SolidCollisionPrimitive;
  private readonly rigidMastPodPrim: SolidCollisionPrimitive;
  private readonly rigidLegPrims: Array<{
    hip: SolidCollisionPrimitive;
    thigh: SolidCollisionPrimitive;
    shin: SolidCollisionPrimitive;
  }> = [];

  constructor(textures: PlatformTexturePack) {
    this.rootGroup.name = 'AgriPupQ12_Root';
    this.bodyGroup.name = 'AgriPupQ12_Body';
    this.bodyGroup.position.set(0, SCENE_LAYOUT.defaultBodyHeight, 0);
    this.rootGroup.add(this.bodyGroup);

    this.setupMountNodes();
    this.buildChassis(textures);
    this.buildCameraMast();
    this.buildLegs();

    const makeRigidBox = (
      id: string,
      localCenter: readonly [number, number, number],
      halfExtents: Vec3Tuple,
    ) => ({
      localCenter,
      prim: {
        id,
        kind: 'box' as const,
        role: 'base' as const,
        rigid: true,
        center: [0, 0, 0] as Vec3Tuple,
        halfExtents,
        quat: [0, 0, 0, 1] as [number, number, number, number],
      },
    });
    const makeRigidCapsule = (id: string, radius: number): SolidCollisionPrimitive => ({
      id,
      kind: 'capsule',
      role: 'base',
      rigid: true,
      a: [0, 0, 0],
      b: [0, 0, 0],
      radius,
    });

    // Accurate rigid OBBs matching modelled AgriPup-Q12 geometry (deck top +0.0395 safely below arm mount +0.045)
    this.rigidBodyBoxSpecs = [
      makeRigidBox('platform_chassis_deck', [0, -0.002, 0.0], [0.113, 0.0415, 0.240]),
      makeRigidBox('platform_nose_box', [0, -0.002, -0.248], [0.084, 0.036, 0.035]),
      makeRigidBox('platform_tail_power_box', [0, -0.002, 0.252], [0.083, 0.032, 0.030]),
      makeRigidBox('platform_battery_compute_box', [0, -0.0015, 0.020], [0.061, 0.0365, 0.075]),
    ];
    this.rigidMastPrim = makeRigidCapsule('platform_camera_mast', 0.009);
    this.rigidMastBracePrim = makeRigidCapsule('platform_mast_brace', 0.007);
    this.rigidMastPodPrim = {
      id: 'platform_mast_cam_pod',
      kind: 'box',
      role: 'base',
      rigid: true,
      center: [0, 0, 0],
      halfExtents: [0.026, 0.018, 0.021],
      quat: [0, 0, 0, 1],
    };
    for (const leg of this.legs) {
      this.rigidLegPrims.push({
        hip: makeRigidCapsule(`platform_leg_${leg.id}_hip`, 0.038),
        thigh: makeRigidCapsule(`platform_leg_${leg.id}_thigh`, 0.022),
        shin: makeRigidCapsule(`platform_leg_${leg.id}_shin`, 0.020),
      });
    }

    this.updatePostureAndGait(
      SCENE_LAYOUT.defaultBodyHeight,
      0,
      0,
      { vx: 0, vy: 0, yawRate: 0 },
      0,
      0,
    );
  }

  private trackGeo<T extends THREE.BufferGeometry>(geo: T): T {
    this.geometries.push(geo);
    return geo;
  }

  private trackMat<T extends THREE.Material>(mat: T): T {
    this.materials.push(mat);
    return mat;
  }

  private setupMountNodes(): void {
    const [ax, ay, az] = SCENE_LAYOUT.armMountLocalOffset;
    this.armMountNode.position.set(ax, ay, az);
    this.armMountNode.name = 'Quadruped_ArmMount';
    this.bodyGroup.add(this.armMountNode);

    const [bx, by, bz] = SCENE_LAYOUT.binMountLocalOffset;
    this.binMountNode.position.set(bx, by, bz);
    this.binMountNode.name = 'Quadruped_BinMount';
    this.bodyGroup.add(this.binMountNode);

    const [mx, my, mz] = MAST_CAM_LOCAL_OFFSET;
    this.mastCamNode.position.set(mx, my, mz);
    this.mastCamNode.quaternion.copy(
      createLookQuaternion(MAST_CAM_LOCAL_OFFSET, MAST_CAM_LOOK_TARGET),
    );
    this.mastCamNode.name = 'Quadruped_MastCamMount';
    this.bodyGroup.add(this.mastCamNode);

    const [fx, fy, fz] = SCENE_LAYOUT.frontCameraLocalOffset;
    this.frontCamNode.position.set(fx, fy, fz);
    this.frontCamNode.quaternion.copy(
      createLookQuaternion(SCENE_LAYOUT.frontCameraLocalOffset, [0.0, -0.14, -1.45]),
    );
    this.frontCamNode.name = 'Quadruped_FrontCamMount';
    this.bodyGroup.add(this.frontCamNode);
  }

  private scaleExtrudeUVs(geo: THREE.ExtrudeGeometry, uvScale: number): void {
    const uvAttr = geo.attributes.uv;
    if (!uvAttr) return;
    for (let i = 0; i < uvAttr.count; i++) {
      uvAttr.setXY(i, uvAttr.getX(i) * uvScale, uvAttr.getY(i) * uvScale);
    }
    uvAttr.needsUpdate = true;
  }

  /** Builds chamfered carbon structural deck plate with physical 3K twill UVs. */
  private createChamferedPlateGeo(
    w: number,
    l: number,
    thickness: number,
    chamfer: number,
  ): THREE.ExtrudeGeometry {
    const hw = w * 0.5;
    const hl = l * 0.5;
    const c = Math.min(chamfer, hw * 0.45, hl * 0.45);
    const shape = new THREE.Shape();
    shape.moveTo(-hw + c, -hl);
    shape.lineTo(hw - c, -hl);
    shape.lineTo(hw, -hl + c);
    shape.lineTo(hw, hl - c);
    shape.lineTo(hw - c, hl);
    shape.lineTo(-hw + c, hl);
    shape.lineTo(-hw, hl - c);
    shape.lineTo(-hw, -hl + c);
    shape.closePath();

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: thickness,
      bevelEnabled: true,
      bevelThickness: 0.0014,
      bevelSize: 0.0014,
      bevelSegments: 2,
    });
    geo.rotateX(Math.PI * 0.5);
    geo.translate(0, thickness * 0.5, 0);
    this.scaleExtrudeUVs(geo, 2.45);
    return this.trackGeo(geo);
  }

  /** Builds a beveled chamfered industrial PETG housing block (for nose cowl, tail block, shrouds). */
  private createBeveledBlockGeo(w: number, h: number, d: number, bevel = 0.0045): THREE.ExtrudeGeometry {
    const hw = Math.max(0.004, w * 0.5 - bevel);
    const hh = Math.max(0.004, h * 0.5 - bevel);
    const r = Math.min(bevel * 1.4, hw * 0.45, hh * 0.45);
    const shape = new THREE.Shape();
    shape.moveTo(-hw + r, -hh);
    shape.lineTo(hw - r, -hh);
    shape.quadraticCurveTo(hw, -hh, hw, -hh + r);
    shape.lineTo(hw, hh - r);
    shape.quadraticCurveTo(hw, hh, hw - r, hh);
    shape.lineTo(-hw + r, hh);
    shape.quadraticCurveTo(-hw, hh, -hw, hh - r);
    shape.lineTo(-hw, -hh + r);
    shape.quadraticCurveTo(-hw, -hh, -hw + r, -hh);

    const depth = Math.max(0.004, d - bevel * 2);
    const geo = new THREE.ExtrudeGeometry(shape, {
      depth,
      bevelEnabled: true,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelSegments: 3,
      curveSegments: 6,
    });
    geo.translate(0, 0, -depth * 0.5);
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  /**
   * Builds a sculpted beveled CNC carbon-fiber thigh link spar with rounded hip/knee bosses
   * and 3 real cut-through oval/truss weight-relief pockets (oriented in the YZ leg plane).
   */
  private createTrussThighSparGeo(length: number, thickness: number): THREE.ExtrudeGeometry {
    const rTop = 0.023;
    const rBot = 0.017;
    const shape = new THREE.Shape();
    // Draw in XY plane: X = Z_leg, Y = Y_leg (0 at hip, -length at knee)
    shape.absarc(0, 0, rTop, 0, Math.PI, false);
    shape.lineTo(-rBot, -length);
    shape.absarc(0, -length, rBot, Math.PI, Math.PI * 2, false);
    shape.lineTo(rTop, 0);

    // 3 machined pill-shaped weight-relief cutouts along the spar centerline
    const cutouts: Array<{ yCenter: number; halfH: number; halfW: number }> = [
      { yCenter: -length * 0.27, halfH: 0.019, halfW: 0.0085 },
      { yCenter: -length * 0.52, halfH: 0.018, halfW: 0.0075 },
      { yCenter: -length * 0.75, halfH: 0.015, halfW: 0.0062 },
    ];

    for (const c of cutouts) {
      const hole = new THREE.Path();
      const hw = c.halfW;
      const hh = c.halfH;
      const rr = Math.min(hw * 0.85, hh * 0.45);
      hole.moveTo(-hw + rr, c.yCenter - hh);
      hole.lineTo(hw - rr, c.yCenter - hh);
      hole.quadraticCurveTo(hw, c.yCenter - hh, hw, c.yCenter - hh + rr);
      hole.lineTo(hw, c.yCenter + hh - rr);
      hole.quadraticCurveTo(hw, c.yCenter + hh, hw - rr, c.yCenter + hh);
      hole.lineTo(-hw + rr, c.yCenter + hh);
      hole.quadraticCurveTo(-hw, c.yCenter + hh, -hw, c.yCenter + hh - rr);
      hole.lineTo(-hw, c.yCenter - hh + rr);
      hole.quadraticCurveTo(-hw, c.yCenter - hh, -hw + rr, c.yCenter - hh);
      shape.holes.push(hole);
    }

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: thickness,
      bevelEnabled: true,
      bevelThickness: 0.0014,
      bevelSize: 0.0014,
      bevelSegments: 2,
      curveSegments: 10,
    });
    // Center extrusion along thickness, then rotate +90 deg around Y so spar lies in YZ leg plane
    geo.translate(0, 0, -thickness * 0.5);
    geo.rotateY(Math.PI * 0.5);
    this.scaleExtrudeUVs(geo, 2.45);
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  /** Builds a sculpted tapered CNC aluminum/PETG shin upper clevis with weight-relief pocket. */
  private createShinClevisGeo(length: number, thickness: number): THREE.ExtrudeGeometry {
    const rTop = 0.0155;
    const rBot = 0.0095;
    const shape = new THREE.Shape();
    shape.absarc(0, 0, rTop, 0, Math.PI, false);
    shape.lineTo(-rBot, -length);
    shape.absarc(0, -length, rBot, Math.PI, Math.PI * 2, false);
    shape.lineTo(rTop, 0);

    // Single elongated weight-relief slot
    const hole = new THREE.Path();
    const yc = -length * 0.46;
    const hw = 0.0046;
    const hh = length * 0.22;
    hole.moveTo(-hw, yc - hh);
    hole.lineTo(hw, yc - hh);
    hole.lineTo(hw, yc + hh);
    hole.lineTo(-hw, yc + hh);
    hole.closePath();
    shape.holes.push(hole);

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: thickness,
      bevelEnabled: true,
      bevelThickness: 0.0012,
      bevelSize: 0.0012,
      bevelSegments: 2,
      curveSegments: 8,
    });
    geo.translate(0, 0, -thickness * 0.5);
    geo.rotateY(Math.PI * 0.5);
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  private buildChassis(textures: PlatformTexturePack): void {
    const carbonMat = this.trackMat(
      new THREE.MeshPhysicalMaterial({
        map: textures.carbonFiber.map,
        normalMap: textures.carbonFiber.normalMap,
        normalScale: new THREE.Vector2(0.36, 0.36),
        roughnessMap: textures.carbonFiber.roughnessMap,
        roughness: 0.46,
        metalness: 0.12,
        clearcoat: 0.22,
        clearcoatRoughness: 0.36,
        envMapIntensity: 0.85,
      }),
    );

    const anodizedMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.anodizedAluminum.map,
        normalMap: textures.anodizedAluminum.normalMap,
        normalScale: new THREE.Vector2(0.4, 0.4),
        roughnessMap: textures.anodizedAluminum.roughnessMap,
        roughness: 0.36,
        metalness: 0.82,
      }),
    );

    const silverMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.silverAluminum.map,
        normalMap: textures.silverAluminum.normalMap,
        roughnessMap: textures.silverAluminum.roughnessMap,
        roughness: 0.28,
        metalness: 0.90,
      }),
    );

    const petgMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.fdmPetgDark.map,
        normalMap: textures.fdmPetgDark.normalMap,
        normalScale: new THREE.Vector2(0.55, 0.55),
        roughnessMap: textures.fdmPetgDark.roughnessMap,
        roughness: 0.74,
        metalness: 0.05,
      }),
    );

    const accentMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x269b65,
        roughness: 0.38,
        metalness: 0.65,
      }),
    );

    const rubberMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1a1c20,
        roughness: 0.88,
        metalness: 0.04,
      }),
    );

    const pawMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.pawRubber.map,
        normalMap: textures.pawRubber.normalMap,
        normalScale: new THREE.Vector2(1.15, 1.15),
        roughnessMap: textures.pawRubber.roughnessMap,
        roughness: 0.90,
        metalness: 0.03,
      }),
    );

    const motorFaceMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.motorFace,
        roughness: 0.32,
        metalness: 0.82,
      }),
    );

    const copperMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xb56734,
        roughness: 0.36,
        metalness: 0.84,
      }),
    );

    const orangeCableMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xd96818,
        roughness: 0.68,
        metalness: 0.06,
      }),
    );

    const estopRedMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xc82424,
        roughness: 0.42,
        metalness: 0.18,
      }),
    );

    const badgeMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.chassisBadgeQuadruped,
        roughness: 0.48,
        metalness: 0.18,
      }),
    );

    const batteryWrapMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1c2026,
        roughness: 0.62,
        metalness: 0.08,
      }),
    );

    const batteryLabelMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.batteryLabel,
        roughness: 0.50,
        metalness: 0.10,
      }),
    );

    const lensGlassMat = this.trackMat(
      new THREE.MeshPhysicalMaterial({
        color: 0x0b1628,
        roughness: 0.05,
        metalness: 0.15,
        clearcoat: 1.0,
        clearcoatRoughness: 0.04,
        reflectivity: 0.95,
      }),
    );

    const ledGreenMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x22ff88,
        emissive: 0x15d96a,
        emissiveIntensity: 1.4,
        roughness: 0.3,
      }),
    );

    const xt60Mat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xe6a817,
        roughness: 0.48,
        metalness: 0.05,
      }),
    );

    // 1. Upper & lower 3K woven carbon-fiber structural deck plates
    const upperPlate = new THREE.Mesh(
      this.createChamferedPlateGeo(0.215, 0.475, 0.004, 0.026),
      carbonMat,
    );
    upperPlate.position.set(0, 0.036, 0.0);
    upperPlate.castShadow = true;
    upperPlate.receiveShadow = true;
    this.bodyGroup.add(upperPlate);

    const lowerPlate = new THREE.Mesh(
      this.createChamferedPlateGeo(0.195, 0.455, 0.004, 0.024),
      carbonMat,
    );
    lowerPlate.position.set(0, -0.040, 0.0);
    lowerPlate.castShadow = true;
    lowerPlate.receiveShadow = true;
    this.bodyGroup.add(lowerPlate);

    // 2. Longitudinal anodized aluminum spine rails & hex standoffs
    const railGeo = this.trackGeo(new THREE.BoxGeometry(0.012, 0.072, 0.415));
    for (const sx of [-1, 1]) {
      const rail = new THREE.Mesh(railGeo, anodizedMat);
      rail.position.set(sx * 0.088, -0.002, 0);
      rail.castShadow = true;
      rail.receiveShadow = true;
      this.bodyGroup.add(rail);
    }

    const standoffGeo = this.trackGeo(new THREE.CylinderGeometry(0.0055, 0.0055, 0.074, 6));
    const boltHeadGeo = this.trackGeo(new THREE.CylinderGeometry(0.004, 0.004, 0.003, 6));
    for (const sx of [-1, 1]) {
      for (const sz of [-0.20, -0.07, 0.07, 0.20]) {
        const s = new THREE.Mesh(standoffGeo, accentMat);
        s.position.set(sx * 0.094, -0.002, sz);
        this.bodyGroup.add(s);

        const b = new THREE.Mesh(boltHeadGeo, silverMat);
        b.position.set(sx * 0.094, 0.0395, sz);
        this.bodyGroup.add(b);
      }
    }

    // 3. Beveled sculpted PETG side shrouds + cooling louver fins + AGRIPUP-Q12 badges + corner M3 bolts
    const sideShroudGeo = this.createBeveledBlockGeo(0.016, 0.064, 0.248, 0.0035);
    const badgeGeo = this.trackGeo(new THREE.PlaneGeometry(0.174, 0.043));
    const sideBoltGeo = this.trackGeo(new THREE.CylinderGeometry(0.0028, 0.0028, 0.003, 6));
    for (const sx of [-1, 1]) {
      const shroud = new THREE.Mesh(sideShroudGeo, petgMat);
      shroud.position.set(sx * 0.104, -0.002, 0.0);
      shroud.castShadow = true;
      shroud.receiveShadow = true;
      this.bodyGroup.add(shroud);

      const badge = new THREE.Mesh(badgeGeo, badgeMat);
      badge.position.set(sx * 0.1126, -0.001, 0.0);
      badge.rotation.y = sx > 0 ? Math.PI * 0.5 : -Math.PI * 0.5;
      this.bodyGroup.add(badge);

      // 4 stainless corner hex screws on each side fairing
      for (const bz of [-0.108, 0.108]) {
        for (const by of [-0.022, 0.020]) {
          const sb = new THREE.Mesh(sideBoltGeo, silverMat);
          sb.rotation.z = Math.PI * 0.5;
          sb.position.set(sx * 0.1128, by, bz);
          this.bodyGroup.add(sb);
        }
      }
    }

    // 4. Beveled Front Nose Cowl + Anodized Brush Bumper + Recessed Front Navigation Camera
    const noseCowl = new THREE.Mesh(this.createBeveledBlockGeo(0.168, 0.068, 0.050, 0.006), petgMat);
    noseCowl.position.set(0, -0.001, -0.238);
    noseCowl.castShadow = true;
    noseCowl.receiveShadow = true;
    this.bodyGroup.add(noseCowl);

    const chinGuard = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.155, 0.012, 0.044)),
      anodizedMat,
    );
    chinGuard.position.set(0, -0.036, -0.244);
    chinGuard.rotation.x = 0.35;
    chinGuard.castShadow = true;
    this.bodyGroup.add(chinGuard);

    // Front tubular aluminum grab/bumper bar
    const frontHandleCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(-0.066, -0.018, -0.258),
      new THREE.Vector3(-0.068, -0.020, -0.278),
      new THREE.Vector3(0.0, -0.022, -0.282),
      new THREE.Vector3(0.068, -0.020, -0.278),
      new THREE.Vector3(0.066, -0.018, -0.258),
    ]);
    const frontHandle = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(frontHandleCurve, 18, 0.0045, 8, false)),
      anodizedMat,
    );
    frontHandle.castShadow = true;
    this.bodyGroup.add(frontHandle);

    // Front camera optical module at frontCamNode
    const frontCamGroup = new THREE.Group();
    const camBody = new THREE.Mesh(
      this.createBeveledBlockGeo(0.052, 0.032, 0.024, 0.0025),
      anodizedMat,
    );
    camBody.position.set(0, 0, 0.010);
    frontCamGroup.add(camBody);

    const camBarrel = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.011, 0.013, 0.014, 20)),
      anodizedMat,
    );
    camBarrel.rotation.x = Math.PI * 0.5;
    camBarrel.position.set(0, 0, -0.003);
    frontCamGroup.add(camBarrel);

    const camGlass = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.0085, 0.0085, 0.003, 18)),
      lensGlassMat,
    );
    camGlass.rotation.x = Math.PI * 0.5;
    camGlass.position.set(0, 0, -0.0095);
    frontCamGroup.add(camGlass);

    const statusLed = new THREE.Mesh(
      this.trackGeo(new THREE.SphereGeometry(0.0026, 8, 8)),
      ledGreenMat,
    );
    statusLed.position.set(0.018, 0.009, -0.002);
    frontCamGroup.add(statusLed);
    this.frontCamNode.add(frontCamGroup);

    // 5. Beveled Rear Tail Power & I/O Pod (vents, recessed XT60 port, E-stop button, rear carry bar)
    const tailGuard = new THREE.Mesh(this.createBeveledBlockGeo(0.166, 0.064, 0.040, 0.0055), petgMat);
    tailGuard.position.set(0, -0.002, 0.242);
    tailGuard.castShadow = true;
    tailGuard.receiveShadow = true;
    this.bodyGroup.add(tailGuard);

    // Machined anodized rear I/O faceplate inset
    const rearFaceplate = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.132, 0.040, 0.004)),
      anodizedMat,
    );
    rearFaceplate.position.set(0, -0.002, 0.261);
    this.bodyGroup.add(rearFaceplate);

    // Rear cooling vent louvers on left side of faceplate
    const louverGeo = this.trackGeo(new THREE.BoxGeometry(0.036, 0.0035, 0.003));
    for (let li = -2; li <= 2; li++) {
      const louver = new THREE.Mesh(louverGeo, rubberMat);
      louver.position.set(-0.038, -0.002 + li * 0.0065, 0.263);
      this.bodyGroup.add(louver);
    }

    // Recessed XT60 charge connector + collar
    const xt60Collar = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.022, 0.016, 0.008)),
      rubberMat,
    );
    xt60Collar.position.set(0.042, -0.008, 0.262);
    this.bodyGroup.add(xt60Collar);

    const xt60 = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.015, 0.010, 0.010)),
      xt60Mat,
    );
    xt60.position.set(0.042, -0.008, 0.264);
    this.bodyGroup.add(xt60);

    // Red anodized field E-stop button + green power LED
    const estop = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.0075, 0.0085, 0.008, 16)),
      estopRedMat,
    );
    estop.rotation.x = Math.PI * 0.5;
    estop.position.set(0.010, 0.004, 0.264);
    this.bodyGroup.add(estop);

    const rearLed = new THREE.Mesh(
      this.trackGeo(new THREE.SphereGeometry(0.0028, 8, 8)),
      ledGreenMat,
    );
    rearLed.position.set(0.042, 0.008, 0.2635);
    this.bodyGroup.add(rearLed);

    // Rear tubular aluminum carry/bump handle
    const rearHandleCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(-0.068, -0.024, 0.258),
      new THREE.Vector3(-0.070, -0.026, 0.278),
      new THREE.Vector3(0.0, -0.026, 0.282),
      new THREE.Vector3(0.070, -0.026, 0.278),
      new THREE.Vector3(0.068, -0.024, 0.258),
    ]);
    const rearHandle = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(rearHandleCurve, 18, 0.0042, 8, false)),
      anodizedMat,
    );
    rearHandle.castShadow = true;
    this.bodyGroup.add(rearHandle);

    // 6. Underslung 6S 5000mAh LiPo Battery Pack (clean top/bottom label)
    const battPack = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.115, 0.044, 0.145)),
      [
        batteryWrapMat,
        batteryWrapMat,
        batteryLabelMat,
        batteryLabelMat,
        batteryWrapMat,
        batteryWrapMat,
      ],
    );
    battPack.position.set(0, -0.014, 0.02);
    battPack.castShadow = true;
    this.bodyGroup.add(battPack);

    const strapGeo = this.trackGeo(new THREE.BoxGeometry(0.122, 0.049, 0.018));
    for (const sz of [-0.025, 0.065]) {
      const strap = new THREE.Mesh(strapGeo, rubberMat);
      strap.position.set(0, -0.014, sz);
      this.bodyGroup.add(strap);
    }

    // 7. Compute Enclosure (Jetson Orin Nano / Pi 5) with CNC aluminum cooling fins
    const computeBox = new THREE.Mesh(
      this.createBeveledBlockGeo(0.105, 0.026, 0.088, 0.0025),
      anodizedMat,
    );
    computeBox.position.set(0, 0.018, 0.005);
    computeBox.castShadow = true;
    this.bodyGroup.add(computeBox);

    const finGeo = this.trackGeo(new THREE.BoxGeometry(0.098, 0.005, 0.003));
    for (let i = -4; i <= 4; i++) {
      const fin = new THREE.Mesh(finGeo, silverMat);
      fin.position.set(0, 0.032, 0.005 + i * 0.009);
      this.bodyGroup.add(fin);
    }

    // 8. Front-top machined aluminum SO-101 Arm Mounting Plate (exact top face at y = +0.045)
    const [ax, ay, az] = SCENE_LAYOUT.armMountLocalOffset;
    const armPlateH = 0.007;
    const armPlate = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.064, 0.068, armPlateH, 24)),
      anodizedMat,
    );
    armPlate.position.set(ax, ay - armPlateH * 0.5, az);
    armPlate.castShadow = true;
    armPlate.receiveShadow = true;
    this.bodyGroup.add(armPlate);

    for (let i = 0; i < 4; i++) {
      const ang = i * Math.PI * 0.5 + Math.PI * 0.25;
      const bolt = new THREE.Mesh(boltHeadGeo, silverMat);
      bolt.position.set(ax + Math.cos(ang) * 0.052, ay + 0.001, az + Math.sin(ang) * 0.052);
      this.bodyGroup.add(bolt);
    }

    // 9. Rear-top vibration-damped Harvest Bin bay cradle (top surface at y = +0.025)
    const [bx, by, bz] = SCENE_LAYOUT.binMountLocalOffset;
    const bayRailGeo = this.trackGeo(new THREE.BoxGeometry(0.205, 0.007, 0.018));
    for (const dz of [-0.058, 0.058]) {
      const bayRail = new THREE.Mesh(bayRailGeo, anodizedMat);
      bayRail.position.set(bx, by - 0.0035, bz + dz);
      bayRail.receiveShadow = true;
      this.bodyGroup.add(bayRail);
    }

    // Dual-tone braided black & agri-orange 3-phase motor cable looms curving from torso to each hip bay
    for (const sz of [-0.165, 0.165]) {
      for (const sx of [-1, 1]) {
        const blackLoop = new THREE.CatmullRomCurve3([
          new THREE.Vector3(sx * 0.082, 0.010, sz * 0.60),
          new THREE.Vector3(sx * 0.112, 0.018, sz * 0.80),
          new THREE.Vector3(sx * 0.115, 0.006, sz * 0.96),
        ]);
        this.bodyGroup.add(
          new THREE.Mesh(this.trackGeo(new THREE.TubeGeometry(blackLoop, 12, 0.0042, 7, false)), rubberMat),
        );

        const orangeLoop = new THREE.CatmullRomCurve3([
          new THREE.Vector3(sx * 0.082, 0.002, sz * 0.62),
          new THREE.Vector3(sx * 0.118, 0.008, sz * 0.82),
          new THREE.Vector3(sx * 0.118, -0.004, sz * 0.97),
        ]);
        this.bodyGroup.add(
          new THREE.Mesh(this.trackGeo(new THREE.TubeGeometry(orangeLoop, 12, 0.0028, 6, false)), orangeCableMat),
        );
      }
    }

    this.bodyGroup.userData.mats = {
      carbonMat,
      anodizedMat,
      silverMat,
      petgMat,
      accentMat,
      rubberMat,
      pawMat,
      motorFaceMat,
      copperMat,
      orangeCableMat,
      lensGlassMat,
      ledGreenMat,
    };
  }

  /**
   * Sleek elevated 8.4 mm matte carbon-fiber camera mast with triangulation brace,
   * flush rear micro-cable, and compact CNC anodized gimbal camera pod.
   */
  private buildCameraMast(): void {
    const mats = this.bodyGroup.userData.mats as Record<string, THREE.Material>;
    const [mx, my, mz] = MAST_CAM_LOCAL_OFFSET;

    // Mount cleanly on left deck rail forward of HarvestBin lip
    const baseX = -0.102;
    const baseY = 0.040;
    const baseZ = 0.032;

    const clampBase = new THREE.Mesh(
      this.createBeveledBlockGeo(0.026, 0.022, 0.034, 0.0025),
      mats.anodizedMat,
    );
    clampBase.position.set(baseX, baseY + 0.006, baseZ);
    clampBase.castShadow = true;
    this.bodyGroup.add(clampBase);

    const startPt = new THREE.Vector3(baseX, baseY + 0.012, baseZ);
    const topPt = new THREE.Vector3(mx - 0.010, my - 0.008, mz);
    const mastCurve = new THREE.LineCurve3(startPt, topPt);
    const mastPole = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(mastCurve, 12, 0.0042, 10, false)),
      mats.carbonMat,
    );
    mastPole.castShadow = true;
    this.bodyGroup.add(mastPole);

    const braceMid = mastCurve.getPoint(0.36);
    const strutCurve = new THREE.LineCurve3(
      new THREE.Vector3(baseX + 0.004, baseY + 0.005, -0.045),
      braceMid,
    );
    const strut = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(strutCurve, 6, 0.0026, 8, false)),
      mats.carbonMat,
    );
    strut.castShadow = true;
    this.bodyGroup.add(strut);

    const cableCurve = new THREE.LineCurve3(
      new THREE.Vector3(baseX - 0.0055, baseY + 0.014, baseZ + 0.003),
      new THREE.Vector3(mx - 0.0155, my - 0.010, mz + 0.003),
    );
    this.bodyGroup.add(
      new THREE.Mesh(this.trackGeo(new THREE.TubeGeometry(cableCurve, 10, 0.0016, 6, false)), mats.rubberMat),
    );

    const collarGeo = this.trackGeo(new THREE.CylinderGeometry(0.0062, 0.0062, 0.007, 10));
    for (const frac of [0.22, 0.54, 0.82]) {
      const cp = mastCurve.getPoint(frac);
      const collar = new THREE.Mesh(collarGeo, mats.anodizedMat);
      collar.position.copy(cp);
      this.bodyGroup.add(collar);
    }

    // Compact CNC anodized machine-vision camera pod at mastCamNode
    const mastCamHead = new THREE.Group();
    const housing = new THREE.Mesh(
      this.createBeveledBlockGeo(0.048, 0.030, 0.028, 0.003),
      mats.anodizedMat,
    );
    housing.position.set(0, 0, 0.016);
    housing.castShadow = true;
    mastCamHead.add(housing);

    const visor = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.050, 0.004, 0.020)),
      mats.petgMat,
    );
    visor.position.set(0, 0.016, 0.002);
    mastCamHead.add(visor);

    const lensRing = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.011, 0.013, 0.012, 20)),
      mats.anodizedMat,
    );
    lensRing.rotation.x = Math.PI * 0.5;
    lensRing.position.set(0, 0, -0.001);
    mastCamHead.add(lensRing);

    const lensGlass = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.0085, 0.0085, 0.003, 18)),
      mats.lensGlassMat,
    );
    lensGlass.rotation.x = Math.PI * 0.5;
    lensGlass.position.set(0, 0, -0.0075);
    mastCamHead.add(lensGlass);

    const mastLed = new THREE.Mesh(
      this.trackGeo(new THREE.SphereGeometry(0.0022, 8, 8)),
      mats.ledGreenMat,
    );
    mastLed.position.set(-0.017, 0.008, 0.001);
    mastCamHead.add(mastLed);

    this.mastCamNode.add(mastCamHead);
  }

  private buildLegs(): void {
    const mats = this.bodyGroup.userData.mats as Record<string, THREE.Material>;

    const configs: Array<{
      id: LegRig['id'];
      sideSign: -1 | 1;
      frontSign: -1 | 1;
      phaseOffset: number;
    }> = [
      { id: 'FL', sideSign: -1, frontSign: -1, phaseOffset: 0.0 },
      { id: 'FR', sideSign: 1, frontSign: -1, phaseOffset: 0.5 },
      { id: 'RL', sideSign: -1, frontSign: 1, phaseOffset: 0.5 },
      { id: 'RR', sideSign: 1, frontSign: 1, phaseOffset: 0.0 },
    ];

    // Shared CNC machined actuator & sculpted carbon leg geometries
    const abdCanGeo = this.trackGeo(new THREE.CylinderGeometry(0.036, 0.036, 0.046, 24));
    const abdFinRingGeo = this.trackGeo(new THREE.CylinderGeometry(0.0378, 0.0378, 0.004, 24));
    const abdCapGeo = this.trackGeo(new THREE.CylinderGeometry(0.029, 0.029, 0.050, 20));
    const copperRingGeo = this.trackGeo(new THREE.CylinderGeometry(0.0335, 0.0335, 0.016, 20));

    const pitchCanGeo = this.trackGeo(new THREE.CylinderGeometry(0.039, 0.039, 0.038, 24));
    const pitchBevelGeo = this.trackGeo(new THREE.CylinderGeometry(0.036, 0.0395, 0.005, 24));
    const pitchFaceDiscGeo = this.trackGeo(new THREE.CircleGeometry(0.0355, 24));
    const pitchBoltGeo = this.trackGeo(new THREE.CylinderGeometry(0.0025, 0.0025, 0.0045, 6));
    const hipYokeGeo = this.createBeveledBlockGeo(this.hipLateralOffset + 0.022, 0.044, 0.046, 0.004);

    // Sculpted beveled CNC carbon thigh spars with real cut-through truss holes!
    const thighSparGeo = this.createTrussThighSparGeo(this.thighLength, 0.0055);
    const thighSpacerGeo = this.trackGeo(new THREE.CylinderGeometry(0.005, 0.005, 0.032, 8));
    thighSpacerGeo.rotateZ(Math.PI * 0.5);
    const thighBeltCoreGeo = this.createBeveledBlockGeo(0.018, this.thighLength * 0.66, 0.015, 0.0025);

    const kneePulleyGeo = this.trackGeo(new THREE.CylinderGeometry(0.022, 0.022, 0.028, 20));
    const kneeFaceGeo = this.trackGeo(new THREE.CircleGeometry(0.018, 18));
    const kneeAxleGeo = this.trackGeo(new THREE.CylinderGeometry(0.0075, 0.0075, 0.038, 12));
    kneeAxleGeo.rotateZ(Math.PI * 0.5);

    const shinClevisGeo = this.createShinClevisGeo(this.shinLength * 0.54, 0.016);
    const shinTubeGeo = this.trackGeo(
      new THREE.CylinderGeometry(0.0108, 0.0082, this.shinLength - 0.014, 16),
    );
    const pawGeo = this.trackGeo(new THREE.SphereGeometry(this.pawRadius, 22, 16));
    const pawCollarGeo = this.trackGeo(new THREE.CylinderGeometry(0.014, 0.018, 0.013, 16));
    const pawTreadBandGeo = this.trackGeo(new THREE.TorusGeometry(this.pawRadius * 0.84, 0.0022, 6, 18));

    const hipX = 0.112;
    const hipY = -0.005;
    const hipZ = 0.182;

    for (const cfg of configs) {
      const hipSocketLocal = new THREE.Vector3(cfg.sideSign * hipX, hipY, cfg.frontSign * hipZ);

      // Fixed hip-abduction QDD actuator drum with radial cooling fins & copper glimpse
      const abdStator = new THREE.Mesh(abdCanGeo, mats.anodizedMat);
      abdStator.rotation.x = Math.PI * 0.5;
      abdStator.position.copy(hipSocketLocal);
      abdStator.castShadow = true;
      this.bodyGroup.add(abdStator);

      for (const fz of [-0.015, 0.0, 0.015]) {
        const fin = new THREE.Mesh(abdFinRingGeo, mats.anodizedMat);
        fin.rotation.x = Math.PI * 0.5;
        fin.position.set(hipSocketLocal.x, hipSocketLocal.y, hipSocketLocal.z + fz);
        this.bodyGroup.add(fin);
      }

      const abdCopper = new THREE.Mesh(copperRingGeo, mats.copperMat);
      abdCopper.rotation.x = Math.PI * 0.5;
      abdCopper.position.copy(hipSocketLocal);
      this.bodyGroup.add(abdCopper);

      const abdCap = new THREE.Mesh(abdCapGeo, mats.accentMat);
      abdCap.rotation.x = Math.PI * 0.5;
      abdCap.position.copy(hipSocketLocal);
      this.bodyGroup.add(abdCap);

      // 1. Hip Abduction Pivot (rotates around local Z)
      const hipAbdPivot = new THREE.Group();
      hipAbdPivot.name = `Leg_${cfg.id}_HipAbd`;
      hipAbdPivot.position.copy(hipSocketLocal);
      this.bodyGroup.add(hipAbdPivot);

      // Beveled CNC anodized hip abduction yoke
      const hipBracket = new THREE.Mesh(hipYokeGeo, mats.anodizedMat);
      hipBracket.position.set(cfg.sideSign * (this.hipLateralOffset * 0.5), 0, 0);
      hipBracket.castShadow = true;
      hipAbdPivot.add(hipBracket);

      // Braided orange + black phase cable arching neatly across hip abduction bracket into pitch drum
      const hipWireCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(cfg.sideSign * 0.008, 0.020, cfg.frontSign * -0.012),
        new THREE.Vector3(cfg.sideSign * (this.hipLateralOffset * 0.55), 0.032, cfg.frontSign * -0.018),
        new THREE.Vector3(cfg.sideSign * (this.hipLateralOffset - 0.010), 0.022, cfg.frontSign * -0.008),
      ]);
      hipAbdPivot.add(
        new THREE.Mesh(
          this.trackGeo(new THREE.TubeGeometry(hipWireCurve, 10, 0.0032, 6, false)),
          mats.orangeCableMat,
        ),
      );

      // Exposed radial brushless QDD hip-pitch actuator drum
      const pitchX = cfg.sideSign * this.hipLateralOffset;
      const pitchDrum = new THREE.Mesh(pitchCanGeo, mats.anodizedMat);
      pitchDrum.rotation.z = Math.PI * 0.5;
      pitchDrum.position.set(pitchX, 0, 0);
      pitchDrum.castShadow = true;
      hipAbdPivot.add(pitchDrum);

      // Radial cooling fin rings on QDD housing perimeter
      for (const fx of [-0.011, 0.0, 0.011]) {
        const fin = new THREE.Mesh(abdFinRingGeo, mats.anodizedMat);
        fin.rotation.z = Math.PI * 0.5;
        fin.position.set(pitchX + fx, 0, 0);
        hipAbdPivot.add(fin);
      }

      const pitchCopper = new THREE.Mesh(copperRingGeo, mats.copperMat);
      pitchCopper.rotation.z = Math.PI * 0.5;
      pitchCopper.position.set(pitchX, 0, 0);
      hipAbdPivot.add(pitchCopper);

      // Chamfered silver aluminum outer bevel collar + radial CNC-lathe motor face disc
      const outerSideX = pitchX + cfg.sideSign * 0.0205;
      const pitchBevel = new THREE.Mesh(pitchBevelGeo, mats.silverMat);
      pitchBevel.rotation.z = cfg.sideSign > 0 ? -Math.PI * 0.5 : Math.PI * 0.5;
      pitchBevel.position.set(outerSideX, 0, 0);
      hipAbdPivot.add(pitchBevel);

      const faceDisc = new THREE.Mesh(pitchFaceDiscGeo, mats.motorFaceMat);
      faceDisc.position.set(pitchX + cfg.sideSign * 0.0235, 0, 0);
      faceDisc.rotation.y = cfg.sideSign > 0 ? Math.PI * 0.5 : -Math.PI * 0.5;
      hipAbdPivot.add(faceDisc);

      // 6 stainless M3 socket-head bolts on outer QDD bolt circle
      const boltPlaneX = pitchX + cfg.sideSign * 0.0242;
      for (let bIdx = 0; bIdx < 6; bIdx++) {
        const ang = (bIdx / 6) * Math.PI * 2 + Math.PI / 6;
        const m3 = new THREE.Mesh(pitchBoltGeo, mats.silverMat);
        m3.rotation.z = Math.PI * 0.5;
        m3.position.set(boltPlaneX, Math.cos(ang) * 0.029, Math.sin(ang) * 0.029);
        hipAbdPivot.add(m3);
      }

      // 2. Hip Pitch Pivot (rotates around local X)
      const hipPitchPivot = new THREE.Group();
      hipPitchPivot.name = `Leg_${cfg.id}_HipPitch`;
      hipPitchPivot.position.set(pitchX, 0, 0);
      hipAbdPivot.add(hipPitchPivot);

      // Twin sculpted beveled CNC carbon-fiber truss thigh plates
      for (const sx of [-0.0155, 0.0155]) {
        const spar = new THREE.Mesh(thighSparGeo, mats.carbonMat);
        spar.position.set(sx, 0, 0);
        spar.castShadow = true;
        spar.receiveShadow = true;
        hipPitchPivot.add(spar);
      }

      // Recessed inner drive-belt spine + anodized cross-spacers + stainless side screws
      const beltCore = new THREE.Mesh(thighBeltCoreGeo, mats.petgMat);
      beltCore.position.set(0, -this.thighLength * 0.5, 0);
      beltCore.castShadow = true;
      hipPitchPivot.add(beltCore);

      for (const frac of [0.16, 0.40, 0.64, 0.86]) {
        const spacer = new THREE.Mesh(thighSpacerGeo, mats.silverMat);
        spacer.position.set(0, -this.thighLength * frac, 0);
        hipPitchPivot.add(spacer);
      }

      // Curved braided knee-encoder micro-cable running cleanly along back of thigh
      const thighCable = new THREE.CatmullRomCurve3([
        new THREE.Vector3(cfg.sideSign * 0.008, -0.025, 0.014),
        new THREE.Vector3(cfg.sideSign * 0.012, -this.thighLength * 0.48, 0.020),
        new THREE.Vector3(cfg.sideSign * 0.009, -this.thighLength + 0.015, 0.014),
      ]);
      hipPitchPivot.add(
        new THREE.Mesh(
          this.trackGeo(new THREE.TubeGeometry(thighCable, 12, 0.0024, 6, false)),
          mats.rubberMat,
        ),
      );

      // Machined knee joint pulley drum + concentric CNC cap + stainless axle
      const kneePulley = new THREE.Mesh(kneePulleyGeo, mats.anodizedMat);
      kneePulley.rotation.z = Math.PI * 0.5;
      kneePulley.position.set(0, -this.thighLength, 0);
      kneePulley.castShadow = true;
      hipPitchPivot.add(kneePulley);

      const kneeCap = new THREE.Mesh(kneeFaceGeo, mats.motorFaceMat);
      kneeCap.position.set(cfg.sideSign * 0.0146, -this.thighLength, 0);
      kneeCap.rotation.y = cfg.sideSign > 0 ? Math.PI * 0.5 : -Math.PI * 0.5;
      hipPitchPivot.add(kneeCap);

      const kneeAxle = new THREE.Mesh(kneeAxleGeo, mats.silverMat);
      kneeAxle.position.set(0, -this.thighLength, 0);
      hipPitchPivot.add(kneeAxle);

      // 3. Knee Pitch Pivot (rotates around local X)
      const kneePitchPivot = new THREE.Group();
      kneePitchPivot.name = `Leg_${cfg.id}_KneePitch`;
      kneePitchPivot.position.set(0, -this.thighLength, 0);
      hipPitchPivot.add(kneePitchPivot);

      // Sculpted beveled CNC upper shin clevis + tapered woven carbon-fiber lower strut
      const shinClevis = new THREE.Mesh(shinClevisGeo, mats.anodizedMat);
      shinClevis.position.set(0, 0, 0);
      shinClevis.castShadow = true;
      shinClevis.receiveShadow = true;
      kneePitchPivot.add(shinClevis);

      const shinTube = new THREE.Mesh(shinTubeGeo, mats.carbonMat);
      shinTube.position.set(0, -this.shinLength * 0.5, 0);
      shinTube.castShadow = true;
      shinTube.receiveShadow = true;
      kneePitchPivot.add(shinTube);

      // Anodized green ankle retention collar + treaded soil-weathered rubber spherical paw
      const pawCollar = new THREE.Mesh(pawCollarGeo, mats.accentMat);
      pawCollar.position.set(0, -this.shinLength + 0.015, 0);
      kneePitchPivot.add(pawCollar);

      const paw = new THREE.Mesh(pawGeo, mats.pawMat);
      paw.position.set(0, -this.shinLength, 0);
      paw.scale.set(1.0, 0.88, 1.08);
      paw.castShadow = true;
      paw.receiveShadow = true;
      kneePitchPivot.add(paw);

      // Raised vulcanized rubber tread bumper band around paw equator
      const treadBand = new THREE.Mesh(pawTreadBandGeo, mats.rubberMat);
      treadBand.rotation.x = Math.PI * 0.5;
      treadBand.position.set(0, -this.shinLength - 0.005, 0);
      kneePitchPivot.add(treadBand);

      const nominalFootRoot = new THREE.Vector3(
        cfg.sideSign * (hipX + this.hipLateralOffset + 0.004),
        this.pawRadius,
        cfg.frontSign * (hipZ + 0.005),
      );

      this.legs.push({
        id: cfg.id,
        sideSign: cfg.sideSign,
        frontSign: cfg.frontSign,
        phaseOffset: cfg.phaseOffset,
        hipSocketLocal,
        nominalFootRoot,
        hipAbdPivot,
        hipPitchPivot,
        kneePitchPivot,
      });
    }
  }

  /**
   * Exact analytical 3-DOF leg IK in the leg's hip-abduction local frame.
   * Convention: +X right, +Y up, -Z forward. Knee bends rearward (+Z) like Go2 / Mini-Cheetah.
   */
  private solveLegIK(
    relFoot: THREE.Vector3,
    sideSign: -1 | 1,
  ): { hipAbd: number; hipPitch: number; kneePitch: number } {
    const h = sideSign * this.hipLateralOffset;
    const px = relFoot.x;
    const py = relFoot.y;
    const pz = relFoot.z;

    const rXySq = px * px + py * py;
    const dPlane = Math.sqrt(Math.max(0.0025, rXySq - h * h));
    let hipAbd = Math.atan2(py, px) - Math.atan2(-dPlane, h);
    while (hipAbd > Math.PI) hipAbd -= Math.PI * 2;
    while (hipAbd < -Math.PI) hipAbd += Math.PI * 2;
    hipAbd = clamp(hipAbd, -0.58, 0.58);

    const l1 = this.thighLength;
    const l2 = this.shinLength;
    const maxReach = l1 + l2 - 0.012;
    const minReach = 0.095;
    const reach = clamp(Math.hypot(dPlane, pz), minReach, maxReach);

    const phi = Math.atan2(-pz, dPlane);
    const cosKnee = clamp((reach * reach - l1 * l1 - l2 * l2) / (2 * l1 * l2), -1, 1);
    const kneePitch = Math.acos(cosKnee);

    const cosGamma = clamp((l1 * l1 + reach * reach - l2 * l2) / (2 * l1 * reach), -1, 1);
    const gamma = Math.acos(cosGamma);
    const hipPitch = phi - gamma;

    // Reused result object: leg IK runs 4x per update and per swept collision sample (zero allocation)
    const out = this.tmpLegIK;
    out.hipAbd = hipAbd;
    out.hipPitch = clamp(hipPitch, -1.65, 1.35);
    out.kneePitch = clamp(kneePitch, 0.18, 2.55);
    return out;
  }

  /** Internal gait filter state (blend + smoothed stride velocity) for exact platform motion snapshots */
  public getGaitBlend(): number {
    return this.gaitBlend;
  }

  public getStrideVx(): number {
    return this.strideVx;
  }

  public getStrideVy(): number {
    return this.strideVy;
  }

  public getStrideYawRate(): number {
    return this.strideYawRate;
  }

  /** Applied trot body heave (m) / roll (rad) (see `oscBob`) */
  public getOscBob(): number {
    return this.oscBob;
  }

  public getOscRoll(): number {
    return this.oscRoll;
  }

  /** Number of floats in the paw state (`getFootState` / `setFootState`) */
  public static readonly FOOT_STATE_LEN = 8;

  /** Copies the root-frame paw x/z state (8 floats) into `out` at `offset` (zero alloc) */
  public getFootState(out: Float64Array, offset: number): void {
    for (let i = 0; i < 8; i++) out[offset + i] = this.footXZ[i];
  }

  /** Restores (b === null) or linearly blends (a -> b at t) the paw state; the next `updatePostureAndGait` uses it */
  public setFootState(a: Float64Array, aOff: number, b: Float64Array | null, bOff: number, t: number): void {
    for (let i = 0; i < 8; i++) {
      const va = a[aOff + i];
      this.footXZ[i] = b ? va + (b[bOff + i] - va) * t : va;
    }
  }

  public setGaitFilterState(
    gaitBlend: number,
    strideVx: number,
    strideVy: number,
    strideYawRate: number,
    oscBob?: number,
    oscRoll?: number,
  ): void {
    this.gaitBlend = gaitBlend;
    this.strideVx = strideVx;
    this.strideVy = strideVy;
    this.strideYawRate = strideYawRate;
    if (oscBob !== undefined) this.oscBob = oscBob;
    if (oscRoll !== undefined) this.oscRoll = oscRoll;
  }

  /**
   * Updates body height/pitch/roll and runs analytical 12-DOF leg IK with
   * brisk, low-heave (<= 3.8 mm) diagonal trotting gait so harvested berries ride calm inside the bin.
   * `holdGaitFilter` re-poses the body & legs from the current gait blend/stride/body-oscillation state
   * without advancing it (exact snapshot restore / swept collision sampling).
   */
  public updatePostureAndGait(
    bodyHeight: number,
    bodyPitch: number,
    bodyRoll: number,
    velCmd: VelocityCommand,
    gaitPhase: number,
    dt: number,
    holdGaitFilter = false,
  ): void {
    const h = clamp(bodyHeight, this.minBodyHeight, this.maxBodyHeight);
    const pitch = clamp(bodyPitch, -this.maxBodyPitch, this.maxBodyPitch);
    const roll = clamp(bodyRoll, -this.maxBodyRoll, this.maxBodyRoll);

    if (!holdGaitFilter) {
      const speedMag = Math.hypot(velCmd.vx, velCmd.vy) + Math.abs(velCmd.yawRate) * 0.28;
      const targetBlend = clamp(speedMag / 0.16, 0, 1);
      const blendRate = dt > 0 ? Math.min(1, dt * 12.0) : 1;
      this.gaitBlend += (targetBlend - this.gaitBlend) * blendRate;
      // Footholds follow the body velocity directly: stance paws are integrated (planted) and swing paws approach
      // their foothold continuously, so a velocity jump (contact halt, reversal) re-targets the swing paws without
      // moving any paw instantly
      this.strideVx = velCmd.vx;
      this.strideVy = velCmd.vy;
      this.strideYawRate = velCmd.yawRate;
    }

    // Stabilized low-heave torso motion (<= 3.8mm heave) for zero-spill berry transport
    if (!holdGaitFilter) {
      const targetBob = this.gaitBlend * Math.sin(gaitPhase * Math.PI * 4) * 0.0036;
      const targetRoll = this.gaitBlend * Math.sin(gaitPhase * Math.PI * 2) * 0.007;
      if (dt > 0) {
        this.oscBob = approachValue(this.oscBob, targetBob, TROT_BOB_SLEW_MPS * dt);
        this.oscRoll = approachValue(this.oscRoll, targetRoll, TROT_ROLL_SLEW_RADPS * dt);
      } else {
        this.oscBob = targetBob;
        this.oscRoll = targetRoll;
      }
    }
    const trotBob = this.oscBob;
    const trotRoll = this.oscRoll;

    this.tmpBodyPos.set(0, h + trotBob, 0);
    this.tmpBodyEuler.set(pitch, 0, roll + trotRoll, 'YXZ');
    this.tmpBodyQuat.setFromEuler(this.tmpBodyEuler);

    this.bodyGroup.position.copy(this.tmpBodyPos);
    this.bodyGroup.quaternion.copy(this.tmpBodyQuat);

    this.tmpBodyInvMat.compose(this.tmpBodyPos, this.tmpBodyQuat, this.tmpScale).invert();

    // Foothold for the current stride: stance lasts half a trot cycle (0.5 / f s), so touching down
    // halfStep = v * (0.5 / f) * 0.5 ahead of the nominal spot centres the planted stance on it. f is taken from the
    // slew-limited stride velocity; in steady walking it equals the platform's gait-phase frequency exactly.
    const stepHalfPeriod = 0.5 / trotFrequencyHz(this.strideVx, this.strideVy, this.strideYawRate);
    const swingClearance = 0.056 * this.gaitBlend;
    const integrate = !holdGaitFilter && dt > 0;
    const resetFeet = !holdGaitFilter && !(dt > 0);
    const dPhase = (((gaitPhase - this.prevGaitPhase) % 1) + 1) % 1;
    const prevPhase = this.prevGaitPhase;
    this.prevGaitPhase = gaitPhase;

    for (let li = 0; li < this.legs.length; li++) {
      const leg = this.legs[li];
      const p = (gaitPhase + leg.phaseOffset) % 1.0;

      const rx = leg.nominalFootRoot.x;
      const rz = leg.nominalFootRoot.z;
      const vLocalX = this.strideVy + this.strideYawRate * rz;
      const vLocalZ = -this.strideVx - this.strideYawRate * rx;
      const halfStepX = clamp(vLocalX * stepHalfPeriod * 0.5, -0.075, 0.075) * this.gaitBlend;
      const halfStepZ = clamp(vLocalZ * stepHalfPeriod * 0.5, -0.105, 0.105) * this.gaitBlend;
      const targetX = rx + halfStepX;
      const targetZ = rz + halfStepZ;
      const fx = li * 2;
      const fz = fx + 1;

      if (resetFeet) {
        // Instant re-sync (construction / reset / mode switch / legacy replay): parametric trot pose
        let strideFrac: number;
        if (p < 0.5) {
          strideFrac = 1.0 - 4.0 * p;
        } else {
          const sw = (p - 0.5) / 0.5;
          strideFrac = -1.0 + 2.0 * (0.5 - 0.5 * Math.cos(sw * Math.PI));
        }
        this.footXZ[fx] = rx + halfStepX * strideFrac;
        this.footXZ[fz] = rz + halfStepZ * strideFrac;
      } else if (integrate) {
        // Advance this leg from its previous phase through this frame's phase increment: stance segments keep
        // the paw planted against their share of the body motion, swing segments move it toward the foothold
        const p0 = (prevPhase + leg.phaseOffset) % 1.0;
        let x = this.footXZ[fx];
        let z = this.footXZ[fz];
        if (dPhase <= 1e-12 || dPhase >= 0.5) {
          // Phase not advancing (standing / creeping): a stance paw stays planted against any residual motion
          if (p0 < 0.5) {
            this.plantedShift(x, z, velCmd, dt);
            x = this.tmpPlanted.x;
            z = this.tmpPlanted.y;
          }
        } else {
          let remaining = dPhase;
          let cur = p0;
          while (remaining > 1e-12) {
            if (cur < 0.5) {
              const seg = Math.min(remaining, 0.5 - cur);
              this.plantedShift(x, z, velCmd, (dt * seg) / dPhase);
              x = this.tmpPlanted.x;
              z = this.tmpPlanted.y;
              cur += seg;
              remaining -= seg;
            } else {
              const seg = Math.min(remaining, 1.0 - cur);
              const s0 = (cur - 0.5) / 0.5;
              const s1 = (cur + seg - 0.5) / 0.5;
              const w0 = 0.5 - 0.5 * Math.cos(s0 * Math.PI);
              const w1 = s1 >= 1 - 1e-9 ? 1 : 0.5 - 0.5 * Math.cos(s1 * Math.PI);
              const k = w0 < 1 - 1e-12 ? (w1 - w0) / (1 - w0) : 1;
              const segDt = (dt * seg) / dPhase;
              // The swing is shaped in the WORLD frame: over this sub-step the paw is first carried like a ground
              // point (no root-frame drift), then moves on the cosine profile toward the world point that will sit at
              // the foothold (targetX, targetZ) at touchdown (tRem from now). So it leaves and meets the ground with
              // ~zero world velocity. (Shaped in the root frame it touched down still moving with the body, sliding
              // up to 4-5 mm on landing after a reversal / at low speed, E2E-V4.)
              this.plantedShift(x, z, velCmd, segDt);
              x = this.tmpPlanted.x;
              z = this.tmpPlanted.y;
              const tRem = Math.max(0, 1 - Math.min(1, s1)) * ((0.5 * dt) / dPhase);
              this.tmpVelInv.vx = -velCmd.vx;
              this.tmpVelInv.vy = -velCmd.vy;
              this.tmpVelInv.yawRate = -velCmd.yawRate;
              this.plantedShift(targetX, targetZ, this.tmpVelInv, tRem);
              let mx = (this.tmpPlanted.x - x) * k;
              let mz = (this.tmpPlanted.y - z) * k;
              // A swing leg has a finite speed: a late re-target (velocity reversal, a paw that was held still at a
              // contact) lands short instead of snapping across (the next swing re-centres it). The envelope goes to
              // zero at lift-off and touchdown, so even a re-targeted paw never scuffs or lands sliding.
              // Envelope: the nominal world cosine swing speed (pi * body speed * sin) plus a re-target allowance
              // that vanishes faster (sin^2), so an accelerating / reversing body cannot drag a landing paw along
              const sMid = 0.5 * (s0 + Math.min(1, s1));
              const sinS = Math.sin(Math.PI * sMid);
              const bodySpeed = Math.hypot(velCmd.vx, velCmd.vy) + Math.abs(velCmd.yawRate) * 0.3;
              const maxMove =
                Math.min(SWING_MAX_SPEED_MPS, Math.PI * 1.15 * bodySpeed * sinS + SWING_RETARGET_SPEED_MPS * sinS * sinS) *
                segDt;
              const mLen = Math.hypot(mx, mz);
              if (mLen > maxMove) {
                mx *= maxMove / mLen;
                mz *= maxMove / mLen;
              }
              x += mx;
              z += mz;
              cur += seg;
              remaining -= seg;
              if (cur >= 1 - 1e-12) cur = 0;
            }
          }
        }
        this.footXZ[fx] = x;
        this.footXZ[fz] = z;
      }

      const liftY = p >= 0.5 ? Math.sin(((p - 0.5) / 0.5) * Math.PI) * swingClearance : 0;
      this.tmpFootRoot.set(this.footXZ[fx], this.pawRadius + liftY, this.footXZ[fz]);

      this.tmpFootBody.copy(this.tmpFootRoot).applyMatrix4(this.tmpBodyInvMat).sub(leg.hipSocketLocal);

      const { hipAbd, hipPitch, kneePitch } = this.solveLegIK(this.tmpFootBody, leg.sideSign);
      leg.hipAbdPivot.rotation.z = hipAbd;
      leg.hipPitchPivot.rotation.x = hipPitch;
      leg.kneePitchPivot.rotation.x = kneePitch;
    }
  }

  /**
   * Root-frame position after `dt` of a world-fixed ground point at root (x, z), seen from the moving root frame
   * (the platform integrates yaw first, then translates along the new heading): rotate by -yawRate*dt, then shift
   * by -(vy, -vx)*dt. Result in `tmpPlanted` (x, y = z).
   */
  private plantedShift(x: number, z: number, vel: VelocityCommand, dt: number): void {
    const ang = -vel.yawRate * dt;
    const c = Math.cos(ang);
    const sn = Math.sin(ang);
    this.tmpPlanted.set(x * c + z * sn - vel.vy * dt, -x * sn + z * c + vel.vx * dt);
  }

  private readNodeWorldPose(node: THREE.Object3D, out?: WorldPose): WorldPose {
    const pose: WorldPose = out ?? {
      position: new THREE.Vector3(),
      quaternion: new THREE.Quaternion(),
    };
    node.getWorldPosition(pose.position);
    node.getWorldQuaternion(pose.quaternion);
    return pose;
  }

  public getArmMountTransform(out?: WorldPose): WorldPose {
    return this.readNodeWorldPose(this.armMountNode, out);
  }

  public getBinMountTransform(out?: WorldPose): WorldPose {
    return this.readNodeWorldPose(this.binMountNode, out);
  }

  public getMastCameraTransform(out?: WorldPose): WorldPose {
    return this.readNodeWorldPose(this.mastCamNode, out);
  }

  public getFrontCameraTransform(out?: WorldPose): WorldPose {
    return this.readNodeWorldPose(this.frontCamNode, out);
  }

  public getBodyWorldPose(out?: WorldPose): WorldPose {
    return this.readNodeWorldPose(this.bodyGroup, out);
  }

  /**
   * Refreshes ONLY the world matrices `getSolidColliders()` reads directly (body + mast cam node; legs and mounts
   * refresh their own parent chain via getWorldPosition). Cheap alternative to a full subtree update for swept
   * collision sampling; the renderer re-syncs every visual mesh before drawing.
   */
  public updateColliderMatrices(): void {
    this.bodyGroup.updateWorldMatrix(true, false);
    this.mastCamNode.updateWorldMatrix(true, false);
  }

  public setPhysicsEnabled(enabled: boolean): void {
    this.physicsEnabled = enabled;
  }

  /**
   * Emits accurate zero-allocation world-space rigid collision primitives (chassis deck, nose,
   * tail/LED/XT60 power pod, battery/compute box, carbon camera mast + brace + pod, and all
   * 12 articulated hip/thigh/shin capsules) tagged `rigid: true`.
   */
  public getSolidColliders(out: SolidCollisionPrimitive[] = []): SolidCollisionPrimitive[] {
    if (!this.physicsEnabled) return out;
    const bodyMat = this.bodyGroup.matrixWorld;
    this.bodyGroup.getWorldQuaternion(this.tmpColQuat);
    const bqx = this.tmpColQuat.x;
    const bqy = this.tmpColQuat.y;
    const bqz = this.tmpColQuat.z;
    const bqw = this.tmpColQuat.w;

    // 1. Chassis deck, front nose/cam, rear power/E-stop pod, battery/compute box
    for (let i = 0; i < this.rigidBodyBoxSpecs.length; i++) {
      const entry = this.rigidBodyBoxSpecs[i];
      const lc = entry.localCenter;
      this.tmpColA.set(lc[0], lc[1], lc[2]).applyMatrix4(bodyMat);
      const p = entry.prim;
      const c = p.center!;
      c[0] = this.tmpColA.x;
      c[1] = this.tmpColA.y;
      c[2] = this.tmpColA.z;
      const q = p.quat!;
      q[0] = bqx;
      q[1] = bqy;
      q[2] = bqz;
      q[3] = bqw;
      out.push(p);
    }

    // 2. Elevated carbon camera mast pole, diagonal brace, and oriented camera pod OBB
    const [mx, my, mz] = MAST_CAM_LOCAL_OFFSET;
    this.tmpColA.set(-0.102, 0.042, 0.032).applyMatrix4(bodyMat);
    this.tmpColB.set(mx - 0.010, my - 0.008, mz).applyMatrix4(bodyMat);
    this.rigidMastPrim.a![0] = this.tmpColA.x;
    this.rigidMastPrim.a![1] = this.tmpColA.y;
    this.rigidMastPrim.a![2] = this.tmpColA.z;
    this.rigidMastPrim.b![0] = this.tmpColB.x;
    this.rigidMastPrim.b![1] = this.tmpColB.y;
    this.rigidMastPrim.b![2] = this.tmpColB.z;
    out.push(this.rigidMastPrim);

    // Brace connects (-0.098, 0.045, -0.045) -> 0.36 along mast pole
    const braceMidX = -0.102 + (mx - 0.010 - -0.102) * 0.36;
    const braceMidY = 0.052 + (my - 0.008 - 0.052) * 0.36;
    const braceMidZ = 0.032 + (mz - 0.032) * 0.36;
    this.tmpColA.set(-0.098, 0.045, -0.045).applyMatrix4(bodyMat);
    this.tmpColB.set(braceMidX, braceMidY, braceMidZ).applyMatrix4(bodyMat);
    this.rigidMastBracePrim.a![0] = this.tmpColA.x;
    this.rigidMastBracePrim.a![1] = this.tmpColA.y;
    this.rigidMastBracePrim.a![2] = this.tmpColA.z;
    this.rigidMastBracePrim.b![0] = this.tmpColB.x;
    this.rigidMastBracePrim.b![1] = this.tmpColB.y;
    this.rigidMastBracePrim.b![2] = this.tmpColB.z;
    out.push(this.rigidMastBracePrim);

    this.tmpColA.set(0, 0.001, 0.011).applyMatrix4(this.mastCamNode.matrixWorld);
    this.mastCamNode.getWorldQuaternion(this.tmpColQuat);
    this.rigidMastPodPrim.center![0] = this.tmpColA.x;
    this.rigidMastPodPrim.center![1] = this.tmpColA.y;
    this.rigidMastPodPrim.center![2] = this.tmpColA.z;
    this.rigidMastPodPrim.quat![0] = this.tmpColQuat.x;
    this.rigidMastPodPrim.quat![1] = this.tmpColQuat.y;
    this.rigidMastPodPrim.quat![2] = this.tmpColQuat.z;
    this.rigidMastPodPrim.quat![3] = this.tmpColQuat.w;
    out.push(this.rigidMastPodPrim);

    // 3. All 4 articulated legs (hip QDD drum + thigh + shin/paw capsules in live world pose)
    for (let i = 0; i < this.legs.length; i++) {
      const leg = this.legs[i];
      const rp = this.rigidLegPrims[i];

      leg.hipAbdPivot.getWorldPosition(this.tmpColC);
      leg.hipPitchPivot.getWorldPosition(this.tmpColA);
      leg.kneePitchPivot.getWorldPosition(this.tmpColB);

      rp.hip.a![0] = this.tmpColC.x;
      rp.hip.a![1] = this.tmpColC.y;
      rp.hip.a![2] = this.tmpColC.z;
      rp.hip.b![0] = this.tmpColA.x;
      rp.hip.b![1] = this.tmpColA.y;
      rp.hip.b![2] = this.tmpColA.z;
      out.push(rp.hip);

      rp.thigh.a![0] = this.tmpColA.x;
      rp.thigh.a![1] = this.tmpColA.y;
      rp.thigh.a![2] = this.tmpColA.z;
      rp.thigh.b![0] = this.tmpColB.x;
      rp.thigh.b![1] = this.tmpColB.y;
      rp.thigh.b![2] = this.tmpColB.z;
      out.push(rp.thigh);

      this.tmpColC.set(0, -this.shinLength, 0).applyMatrix4(leg.kneePitchPivot.matrixWorld);
      rp.shin.a![0] = this.tmpColB.x;
      rp.shin.a![1] = this.tmpColB.y;
      rp.shin.a![2] = this.tmpColB.z;
      rp.shin.b![0] = this.tmpColC.x;
      rp.shin.b![1] = this.tmpColC.y;
      rp.shin.b![2] = this.tmpColC.z;
      out.push(rp.shin);
    }

    return out;
  }

  public dispose(): void {
    for (const g of this.geometries) g.dispose();
    for (const m of this.materials) m.dispose();
    this.geometries.length = 0;
    this.materials.length = 0;
  }
}
