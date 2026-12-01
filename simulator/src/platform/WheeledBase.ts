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
import { MAST_CAM_LOCAL_OFFSET, MAST_CAM_LOOK_TARGET } from './QuadrupedBase';

export const LEROVER_4WD_SPECS: PlatformSpecs = {
  id: 'rover',
  name: 'LeRover-4WD',
  tagline: 'Ultra-Budget 4WD Agricultural Mini-Rover (Rocker-Spring)',
  estimatedCostUsd: '$280 – $420 DIY',
  payloadKg: 8.0,
  massKg: 4.6,
  footprintM: [0.54, 0.36, 0.34],
  pros: [
    'Ultra-cheap 2020 extrusion + 4× planetary hub gearmotor BOM (~$340)',
    'High 6–10 kg payload margin & zero static holding power (3.5 hr runtime)',
    'Chunky knobby agricultural rubber tires outperform LeKiwi omni-wheels on soil/mulch',
    'Passive coil-spring rocker suspension with rugged, dead-simple field maintenance',
  ],
  cons: [
    'Fixed deck height (cannot crouch/pitch to help SO-101 reach high/low berries)',
    'Non-holonomic skid-steering tears loose mulch during tight turns',
  ],
};

/**
 * Max slew of the acceleration squat pitch (rad/s): the full 0.025 rad squat takes ~42 ms of sim time (2-3 frames at
 * 60 fps; at 20 fps one 50 ms frame can cover it, still at this rate), so the chassis never snaps to the squat.
 */
const ROVER_SQUAT_RATE_RAD_S = 0.6;
/** Max slew of the rolling heave/jitter/bump amplitude factor (1/s): 0 -> 1 in 125 ms */
const ROVER_ROLLING_FACTOR_RATE = 8.0;

interface WheelRig {
  sideSign: -1 | 1;
  frontSign: -1 | 1;
  swingArmPivot: THREE.Group;
  wheelSpinGroup: THREE.Group;
  springMesh: THREE.Mesh;
  baseSwingAngle: number;
  spinAngle: number;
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
 * LeRover-4WD: Toggleable ultra-cheap 4WD skid-steer agricultural mini-rover.
 * Built with 2020 brushed aluminum extrusions, fine 3K carbon top deck, chunky knobby
 * soil-weathered rubber tires, beveled CNC rocker swing-arms with weight-relief cutouts,
 * amber helical coil-over shocks, braided motor cable looms, and identical SO-101 / HarvestBin / Camera mounts.
 */
export class WheeledBase {
  public readonly rootGroup = new THREE.Group();
  public readonly bodyGroup = new THREE.Group();

  public readonly fixedBodyHeight = 0.34;
  private readonly wheelRadius = 0.072;
  private readonly wheelWidth = 0.052;
  private readonly trackHalfWidth = 0.155;
  private readonly wheelbaseHalf = 0.175;

  private readonly wheels: WheelRig[] = [];
  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly materials: THREE.Material[] = [];

  private readonly armMountNode = new THREE.Object3D();
  private readonly binMountNode = new THREE.Object3D();
  private readonly mastCamNode = new THREE.Object3D();
  private readonly frontCamNode = new THREE.Object3D();

  private distanceTraveled = 0;
  private smoothedVx = 0;
  /** Last acceleration squat pitch (rad) and rolling-speed factor (0..1) applied by the drive update */
  private pitchSquat = 0;
  private rollingFactor = 0;
  private physicsEnabled = true;
  private readonly tmpColA = new THREE.Vector3();
  private readonly tmpColB = new THREE.Vector3();
  private readonly tmpColQuat = new THREE.Quaternion();

  /** Pre-allocated zero-GC rigid rover primitives (deck, extrusion frame, battery, bumper/cam, mast, wheels, suspension). */
  private readonly rigidBodyBoxSpecs: ReadonlyArray<{
    localCenter: readonly [number, number, number];
    prim: SolidCollisionPrimitive;
  }>;
  private readonly rigidMastPrim: SolidCollisionPrimitive;
  private readonly rigidMastBracePrim: SolidCollisionPrimitive;
  private readonly rigidMastPodPrim: SolidCollisionPrimitive;
  private readonly rigidWheelPrims: SolidCollisionPrimitive[] = [];
  private readonly rigidSuspensionPrims: SolidCollisionPrimitive[] = [];

  constructor(textures: PlatformTexturePack) {
    this.rootGroup.name = 'LeRover4WD_Root';
    this.bodyGroup.name = 'LeRover4WD_Body';
    this.bodyGroup.position.set(0, this.fixedBodyHeight, 0);
    this.rootGroup.add(this.bodyGroup);

    this.setupMountNodes();
    this.buildFrameAndDeck(textures);
    this.buildSuspensionAndWheels();
    this.buildCameraMast();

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

    // Accurate rigid OBBs matching LeRover-4WD 2020 extrusion frame, carbon deck (+0.039 top, below arm mount +0.045), battery & front bumper/cam
    this.rigidBodyBoxSpecs = [
      makeRigidBox('platform_chassis_deck', [0, 0.0265, 0.0], [0.115, 0.0125, 0.245]),
      makeRigidBox('platform_chassis_frame', [0, -0.0905, 0.0], [0.115, 0.1145, 0.245]),
      makeRigidBox('platform_battery_box', [0, -0.154, -0.010], [0.070, 0.029, 0.155]),
      makeRigidBox('platform_front_cam_box', [0, 0.011, -0.256], [0.034, 0.022, 0.020]),
      makeRigidBox('platform_front_bumper', [0, -0.175, -0.262], [0.128, 0.014, 0.028]),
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
    for (let i = 0; i < this.wheels.length; i++) {
      this.rigidWheelPrims.push(makeRigidCapsule(`platform_wheel_${i}`, this.wheelRadius + 0.004));
      this.rigidSuspensionPrims.push(makeRigidCapsule(`platform_suspension_${i}`, 0.022));
    }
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
    this.armMountNode.name = 'Rover_ArmMount';
    this.bodyGroup.add(this.armMountNode);

    const [bx, by, bz] = SCENE_LAYOUT.binMountLocalOffset;
    this.binMountNode.position.set(bx, by, bz);
    this.binMountNode.name = 'Rover_BinMount';
    this.bodyGroup.add(this.binMountNode);

    const [mx, my, mz] = MAST_CAM_LOCAL_OFFSET;
    this.mastCamNode.position.set(mx, my, mz);
    this.mastCamNode.quaternion.copy(
      createLookQuaternion(MAST_CAM_LOCAL_OFFSET, MAST_CAM_LOOK_TARGET),
    );
    this.mastCamNode.name = 'Rover_MastCamMount';
    this.bodyGroup.add(this.mastCamNode);

    const [fx, fy, fz] = SCENE_LAYOUT.frontCameraLocalOffset;
    this.frontCamNode.position.set(fx, fy, fz);
    this.frontCamNode.quaternion.copy(
      createLookQuaternion(SCENE_LAYOUT.frontCameraLocalOffset, [0.0, -0.14, -1.45]),
    );
    this.frontCamNode.name = 'Rover_FrontCamMount';
    this.bodyGroup.add(this.frontCamNode);
  }

  /** Builds a beveled CNC aluminum rocker swing-arm with a pill-shaped weight-relief cutout. */
  private createRockerArmGeo(length: number, thickness: number): THREE.ExtrudeGeometry {
    const rEnd = 0.013;
    const shape = new THREE.Shape();
    shape.absarc(0, 0, rEnd, Math.PI * 0.5, Math.PI * 1.5, false);
    shape.lineTo(length, -rEnd);
    shape.absarc(length, 0, rEnd, -Math.PI * 0.5, Math.PI * 0.5, false);
    shape.lineTo(0, rEnd);

    if (length > 0.05) {
      const hole = new THREE.Path();
      const x0 = length * 0.28;
      const x1 = length * 0.72;
      const hh = 0.0052;
      hole.moveTo(x0, -hh);
      hole.lineTo(x1, -hh);
      hole.lineTo(x1, hh);
      hole.lineTo(x0, hh);
      hole.closePath();
      shape.holes.push(hole);
    }

    const geo = new THREE.ExtrudeGeometry(shape, {
      depth: thickness,
      bevelEnabled: true,
      bevelThickness: 0.0014,
      bevelSize: 0.0014,
      bevelSegments: 2,
      curveSegments: 8,
    });
    geo.translate(-length * 0.5, 0, -thickness * 0.5);
    geo.rotateY(Math.PI * 0.5);
    geo.computeVertexNormals();
    return this.trackGeo(geo);
  }

  private buildFrameAndDeck(textures: PlatformTexturePack): void {
    const silverExtrusionMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.silverAluminum.map,
        normalMap: textures.silverAluminum.normalMap,
        normalScale: new THREE.Vector2(0.35, 0.35),
        roughnessMap: textures.silverAluminum.roughnessMap,
        roughness: 0.32,
        metalness: 0.86,
      }),
    );

    const darkAnodizedMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.anodizedAluminum.map,
        normalMap: textures.anodizedAluminum.normalMap,
        normalScale: new THREE.Vector2(0.4, 0.4),
        roughnessMap: textures.anodizedAluminum.roughnessMap,
        roughness: 0.38,
        metalness: 0.80,
      }),
    );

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

    const springAmberMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xe68a19,
        roughness: 0.36,
        metalness: 0.55,
      }),
    );

    const orangeCableMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xd96818,
        roughness: 0.68,
        metalness: 0.06,
      }),
    );

    const badgeMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.chassisBadgeRover,
        roughness: 0.48,
        metalness: 0.18,
      }),
    );

    const batteryWrapMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1b1f25,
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

    const rubberMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x1b1d21,
        roughness: 0.88,
        metalness: 0.04,
      }),
    );

    const lensGlassMat = this.trackMat(
      new THREE.MeshPhysicalMaterial({
        color: 0x0b1628,
        roughness: 0.05,
        metalness: 0.15,
        clearcoat: 1.0,
        clearcoatRoughness: 0.04,
      }),
    );

    const ledAmberMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xffb830,
        emissive: 0xe68a00,
        emissiveIntensity: 1.4,
        roughness: 0.3,
      }),
    );

    const tireMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        map: textures.knobbyTire.map,
        normalMap: textures.knobbyTire.normalMap,
        normalScale: new THREE.Vector2(1.35, 1.35),
        roughnessMap: textures.knobbyTire.roughnessMap,
        roughness: 0.90,
        metalness: 0.03,
      }),
    );

    const sidewallMat = this.trackMat(
      new THREE.MeshStandardMaterial({
        color: 0x262422, // subtle field-soil dust undertone on rubber sidewall
        normalMap: textures.fdmPetgDark.normalMap,
        normalScale: new THREE.Vector2(0.24, 0.24),
        roughness: 0.90,
        metalness: 0.03,
      }),
    );

    this.bodyGroup.userData.mats = {
      silverExtrusionMat,
      darkAnodizedMat,
      carbonMat,
      petgMat,
      springAmberMat,
      orangeCableMat,
      rubberMat,
      lensGlassMat,
      ledAmberMat,
      tireMat,
      sidewallMat,
    };

    const addBar = (
      w: number,
      h: number,
      d: number,
      x: number,
      y: number,
      z: number,
      mat: THREE.Material,
    ) => {
      const m = new THREE.Mesh(this.trackGeo(new THREE.BoxGeometry(w, h, d)), mat);
      m.position.set(x, y, z);
      m.castShadow = true;
      m.receiveShadow = true;
      this.bodyGroup.add(m);
      return m;
    };

    // 1. Lower & Upper 2020 Aluminum Extrusion Box Frame
    const lowerY = -0.195;
    const upperDeckY = 0.024;
    const frameW = 0.210;
    const frameL = 0.470;
    const ex = 0.020;

    for (const sx of [-1, 1]) {
      addBar(ex, ex, frameL, sx * (frameW * 0.5), lowerY, 0, silverExtrusionMat);
      addBar(0.002, 0.006, frameL - 0.01, sx * (frameW * 0.5 + ex * 0.5), lowerY, 0, darkAnodizedMat);
      addBar(ex, ex, frameL, sx * (frameW * 0.5), upperDeckY, 0, silverExtrusionMat);
      addBar(0.002, 0.006, frameL - 0.01, sx * (frameW * 0.5 + ex * 0.5), upperDeckY, 0, darkAnodizedMat);
    }
    for (const sz of [-1, 1]) {
      addBar(frameW + ex, ex, ex, 0, lowerY, sz * (frameL * 0.5), silverExtrusionMat);
      addBar(frameW + ex, ex, ex, 0, upperDeckY, sz * (frameL * 0.5), silverExtrusionMat);
    }
    addBar(frameW, ex, ex, 0, upperDeckY, -0.10, silverExtrusionMat);
    addBar(frameW, ex, ex, 0, upperDeckY, 0.06, silverExtrusionMat);
    addBar(frameW, ex, ex, 0, upperDeckY, 0.19, silverExtrusionMat);

    const colH = upperDeckY - lowerY;
    const colMidY = (upperDeckY + lowerY) * 0.5;
    const m5BoltGeo = this.trackGeo(new THREE.CylinderGeometry(0.0038, 0.0038, 0.004, 6));
    for (const sx of [-1, 1]) {
      for (const sz of [-0.215, 0.02, 0.215]) {
        addBar(ex, colH, ex, sx * (frameW * 0.5), colMidY, sz, silverExtrusionMat);
        addBar(0.026, 0.026, 0.026, sx * (frameW * 0.5 - 0.004), upperDeckY - 0.014, sz, darkAnodizedMat);
        addBar(0.026, 0.026, 0.026, sx * (frameW * 0.5 - 0.004), lowerY + 0.014, sz, darkAnodizedMat);

        // Stainless M5 hex socket bolts on extrusion joints
        const bTop = new THREE.Mesh(m5BoltGeo, silverExtrusionMat);
        bTop.rotation.z = Math.PI * 0.5;
        bTop.position.set(sx * (frameW * 0.5 + ex * 0.5 + 0.0015), upperDeckY, sz);
        this.bodyGroup.add(bTop);

        const bBot = new THREE.Mesh(m5BoltGeo, silverExtrusionMat);
        bBot.rotation.z = Math.PI * 0.5;
        bBot.position.set(sx * (frameW * 0.5 + ex * 0.5 + 0.0015), lowerY, sz);
        this.bodyGroup.add(bBot);
      }
    }

    // 2. Lower Electronics Tray + 6S LiPo Pack + Braided Looms
    addBar(frameW - 0.014, 0.006, frameL - 0.03, 0, lowerY + 0.012, 0, darkAnodizedMat);

    const batt = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.125, 0.052, 0.165)),
      [
        batteryWrapMat,
        batteryWrapMat,
        batteryLabelMat,
        batteryWrapMat,
        batteryWrapMat,
        batteryWrapMat,
      ],
    );
    batt.position.set(0, lowerY + 0.042, 0.06);
    batt.castShadow = true;
    batt.receiveShadow = true;
    this.bodyGroup.add(batt);

    for (const sz of [0.015, 0.105]) {
      addBar(0.130, 0.056, 0.018, 0, lowerY + 0.042, sz, rubberMat);
    }

    // Compute & motor driver box + braided black/orange umbilical cables
    addBar(0.140, 0.046, 0.120, 0, lowerY + 0.040, -0.105, darkAnodizedMat);
    const loomCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(-0.04, lowerY + 0.062, -0.095),
      new THREE.Vector3(-0.055, -0.065, -0.085),
      new THREE.Vector3(-0.035, upperDeckY + 0.006, -0.095),
    ]);
    this.bodyGroup.add(
      new THREE.Mesh(this.trackGeo(new THREE.TubeGeometry(loomCurve, 12, 0.005, 8, false)), rubberMat),
    );
    const orangeUmbilical = new THREE.CatmullRomCurve3([
      new THREE.Vector3(-0.025, lowerY + 0.062, -0.090),
      new THREE.Vector3(-0.042, -0.065, -0.080),
      new THREE.Vector3(-0.022, upperDeckY + 0.006, -0.090),
    ]);
    this.bodyGroup.add(
      new THREE.Mesh(this.trackGeo(new THREE.TubeGeometry(orangeUmbilical, 12, 0.0032, 6, false)), orangeCableMat),
    );

    // Side protective aluminum panels with LEROVER-4WD nameplate badges
    const badgeGeo = this.trackGeo(new THREE.PlaneGeometry(0.195, 0.048));
    for (const sx of [-1, 1]) {
      addBar(0.004, 0.088, 0.24, sx * (frameW * 0.5 + 0.009), colMidY + 0.015, 0.0, darkAnodizedMat);
      const badge = new THREE.Mesh(badgeGeo, badgeMat);
      badge.position.set(sx * (frameW * 0.5 + 0.012), colMidY + 0.015, 0.0);
      badge.rotation.y = sx > 0 ? Math.PI * 0.5 : -Math.PI * 0.5;
      this.bodyGroup.add(badge);
    }

    // 3. Upper 3K Carbon Composite Deck Plate + Machined SO-101 Arm Mount Plate
    addBar(frameW + 0.014, 0.005, 0.24, 0, upperDeckY + 0.012, -0.105, carbonMat);

    const [ax, ay, az] = SCENE_LAYOUT.armMountLocalOffset;
    const armPlateH = 0.011;
    const armPlate = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.064, 0.068, armPlateH, 24)),
      darkAnodizedMat,
    );
    armPlate.position.set(ax, ay - armPlateH * 0.5, az);
    armPlate.castShadow = true;
    armPlate.receiveShadow = true;
    this.bodyGroup.add(armPlate);

    const [bx, by, bz] = SCENE_LAYOUT.binMountLocalOffset;
    addBar(0.215, 0.008, 0.155, bx, by - 0.004, bz, darkAnodizedMat);

    // 4. Front Protective Tubular Brush Bumper + Front Wide-Angle Navigation Camera
    const bumperCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(-0.115, lowerY + 0.015, -0.235),
      new THREE.Vector3(-0.125, lowerY + 0.020, -0.275),
      new THREE.Vector3(0.0, lowerY + 0.022, -0.285),
      new THREE.Vector3(0.125, lowerY + 0.020, -0.275),
      new THREE.Vector3(0.115, lowerY + 0.015, -0.235),
    ]);
    const bumperTube = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(bumperCurve, 20, 0.008, 10, false)),
      darkAnodizedMat,
    );
    bumperTube.castShadow = true;
    this.bodyGroup.add(bumperTube);

    const [fx, fy, fz] = SCENE_LAYOUT.frontCameraLocalOffset;
    addBar(0.065, 0.010, 0.042, fx, fy - 0.018, fz + 0.024, darkAnodizedMat);

    const frontCam = new THREE.Group();
    const fBody = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.052, 0.032, 0.024)),
      petgMat,
    );
    fBody.position.set(0, 0, 0.010);
    frontCam.add(fBody);

    const fBarrel = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.011, 0.013, 0.014, 18)),
      darkAnodizedMat,
    );
    fBarrel.rotation.x = Math.PI * 0.5;
    fBarrel.position.set(0, 0, -0.003);
    frontCam.add(fBarrel);

    const fGlass = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.0085, 0.0085, 0.003, 16)),
      lensGlassMat,
    );
    fGlass.rotation.x = Math.PI * 0.5;
    fGlass.position.set(0, 0, -0.0095);
    frontCam.add(fGlass);

    const fLed = new THREE.Mesh(
      this.trackGeo(new THREE.SphereGeometry(0.0026, 8, 8)),
      ledAmberMat,
    );
    fLed.position.set(0.018, 0.009, -0.0015);
    frontCam.add(fLed);
    this.frontCamNode.add(frontCam);
  }

  private createCoilSpringGeo(radius: number, length: number, turns: number): THREE.TubeGeometry {
    const pts: THREE.Vector3[] = [];
    const steps = turns * 12;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const ang = t * turns * Math.PI * 2;
      pts.push(new THREE.Vector3(Math.cos(ang) * radius, -t * length, Math.sin(ang) * radius));
    }
    const curve = new THREE.CatmullRomCurve3(pts);
    return this.trackGeo(new THREE.TubeGeometry(curve, steps, 0.0028, 6, false));
  }

  private buildSuspensionAndWheels(): void {
    const mats = this.bodyGroup.userData.mats as Record<string, THREE.Material>;

    const axleY = this.wheelRadius - this.fixedBodyHeight;
    const pivotY = -0.195;

    const treadGeo = this.trackGeo(
      new THREE.CylinderGeometry(this.wheelRadius, this.wheelRadius, this.wheelWidth, 28, 1, true),
    );
    treadGeo.rotateZ(Math.PI * 0.5);

    const sideDiscGeo = this.trackGeo(
      new THREE.CylinderGeometry(this.wheelRadius, this.wheelRadius * 0.96, this.wheelWidth * 0.98, 24),
    );
    sideDiscGeo.rotateZ(Math.PI * 0.5);

    const rimGeo = this.trackGeo(
      new THREE.CylinderGeometry(this.wheelRadius * 0.56, this.wheelRadius * 0.56, this.wheelWidth + 0.004, 18),
    );
    rimGeo.rotateZ(Math.PI * 0.5);

    const hubCapGeo = this.trackGeo(
      new THREE.CylinderGeometry(0.016, 0.018, this.wheelWidth + 0.010, 12),
    );
    hubCapGeo.rotateZ(Math.PI * 0.5);

    const lugGeo = this.trackGeo(new THREE.BoxGeometry(this.wheelWidth * 0.88, 0.009, 0.014));
    const motorCanGeo = this.trackGeo(new THREE.CylinderGeometry(0.022, 0.022, 0.068, 16));
    motorCanGeo.rotateZ(Math.PI * 0.5);

    const springGeo = this.createCoilSpringGeo(0.011, 0.088, 6);
    const damperShaftGeo = this.trackGeo(new THREE.CylinderGeometry(0.0045, 0.0045, 0.095, 10));
    const shockCapGeo = this.trackGeo(new THREE.CylinderGeometry(0.013, 0.013, 0.008, 12));

    const wheelConfigs: Array<{ sideSign: -1 | 1; frontSign: -1 | 1 }> = [
      { sideSign: -1, frontSign: -1 },
      { sideSign: 1, frontSign: -1 },
      { sideSign: -1, frontSign: 1 },
      { sideSign: 1, frontSign: 1 },
    ];

    for (const cfg of wheelConfigs) {
      const wheelZ = cfg.frontSign * this.wheelbaseHalf;
      const pivotZ = cfg.frontSign * (this.wheelbaseHalf - 0.065);
      const wheelX = cfg.sideSign * this.trackHalfWidth;

      const swingArmPivot = new THREE.Group();
      swingArmPivot.position.set(cfg.sideSign * 0.108, pivotY, pivotZ);
      this.bodyGroup.add(swingArmPivot);

      const dz = wheelZ - pivotZ;
      const dy = axleY - pivotY;
      const armLen = Math.hypot(dz, dy);
      const baseSwingAngle = Math.atan2(dy, dz);

      // Beveled CNC aluminum rocker swing-arm with weight-relief pocket
      const armBeam = new THREE.Mesh(this.createRockerArmGeo(armLen, 0.014), mats.darkAnodizedMat);
      armBeam.position.set(cfg.sideSign * 0.010, dy * 0.5, dz * 0.5);
      armBeam.rotation.x = -Math.atan2(dy, Math.abs(dz)) * cfg.frontSign;
      armBeam.castShadow = true;
      swingArmPivot.add(armBeam);

      // Planetary 24V hub gearmotor can + braided motor power cable back to lower bay
      const motorCan = new THREE.Mesh(motorCanGeo, mats.darkAnodizedMat);
      motorCan.position.set(cfg.sideSign * 0.002, dy, dz);
      motorCan.castShadow = true;
      swingArmPivot.add(motorCan);

      const hubWire = new THREE.CatmullRomCurve3([
        new THREE.Vector3(cfg.sideSign * -0.024, dy + 0.012, dz),
        new THREE.Vector3(cfg.sideSign * -0.036, dy * 0.45, dz * 0.5),
        new THREE.Vector3(cfg.sideSign * -0.034, 0.025, 0),
      ]);
      swingArmPivot.add(
        new THREE.Mesh(
          this.trackGeo(new THREE.TubeGeometry(hubWire, 10, 0.0032, 6, false)),
          mats.orangeCableMat,
        ),
      );

      // Coil-over shock absorber with anodized top/bottom spring perch caps
      const shockGroup = new THREE.Group();
      shockGroup.position.set(cfg.sideSign * 0.118, pivotY + 0.026, wheelZ * 0.88);
      this.bodyGroup.add(shockGroup);

      const topCap = new THREE.Mesh(shockCapGeo, mats.darkAnodizedMat);
      shockGroup.add(topCap);

      const springMesh = new THREE.Mesh(springGeo, mats.springAmberMat);
      springMesh.castShadow = true;
      shockGroup.add(springMesh);

      const damperShaft = new THREE.Mesh(damperShaftGeo, mats.silverExtrusionMat);
      damperShaft.position.set(0, -0.045, 0);
      shockGroup.add(damperShaft);

      const wheelSpinGroup = new THREE.Group();
      wheelSpinGroup.position.set(wheelX - cfg.sideSign * 0.108, dy, dz);
      swingArmPivot.add(wheelSpinGroup);

      const coreMesh = new THREE.Mesh(sideDiscGeo, mats.sidewallMat);
      coreMesh.castShadow = true;
      coreMesh.receiveShadow = true;
      wheelSpinGroup.add(coreMesh);

      const treadMesh = new THREE.Mesh(treadGeo, mats.tireMat);
      treadMesh.castShadow = true;
      treadMesh.receiveShadow = true;
      wheelSpinGroup.add(treadMesh);

      const numCleats = 12;
      for (let i = 0; i < numCleats; i++) {
        const ang = (i / numCleats) * Math.PI * 2;
        const cleat = new THREE.Mesh(lugGeo, mats.sidewallMat);
        cleat.position.set(
          (i % 2 === 0 ? 1 : -1) * 0.004,
          Math.cos(ang) * (this.wheelRadius - 0.001),
          Math.sin(ang) * (this.wheelRadius - 0.001),
        );
        cleat.rotation.x = -ang;
        cleat.rotation.y = (i % 2 === 0 ? 1 : -1) * 0.22;
        cleat.castShadow = true;
        wheelSpinGroup.add(cleat);
      }

      const rim = new THREE.Mesh(rimGeo, mats.petgMat);
      wheelSpinGroup.add(rim);

      const hubCap = new THREE.Mesh(hubCapGeo, mats.springAmberMat);
      wheelSpinGroup.add(hubCap);

      const spokeGeo = this.trackGeo(
        new THREE.BoxGeometry(this.wheelWidth + 0.007, 0.009, this.wheelRadius * 1.02),
      );
      for (let s = 0; s < 5; s++) {
        const spoke = new THREE.Mesh(spokeGeo, mats.silverExtrusionMat);
        spoke.rotation.x = (s / 5) * Math.PI;
        wheelSpinGroup.add(spoke);
      }

      this.wheels.push({
        sideSign: cfg.sideSign,
        frontSign: cfg.frontSign,
        swingArmPivot,
        wheelSpinGroup,
        springMesh,
        baseSwingAngle,
        spinAngle: 0,
      });
    }
  }

  /** Matching sleek elevated 8.4 mm carbon mast & CNC camera pod aligned identically with AgriPup-Q12. */
  private buildCameraMast(): void {
    const mats = this.bodyGroup.userData.mats as Record<string, THREE.Material>;
    const [mx, my, mz] = MAST_CAM_LOCAL_OFFSET;

    const baseX = -0.105;
    const baseY = 0.032;
    const baseZ = 0.032;

    const clamp = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.026, 0.022, 0.034)),
      mats.darkAnodizedMat,
    );
    clamp.position.set(baseX, baseY + 0.006, baseZ);
    clamp.castShadow = true;
    this.bodyGroup.add(clamp);

    const startPt = new THREE.Vector3(baseX, baseY + 0.012, baseZ);
    const topPt = new THREE.Vector3(mx - 0.010, my - 0.008, mz);
    const mastCurve = new THREE.LineCurve3(startPt, topPt);
    const pole = new THREE.Mesh(
      this.trackGeo(new THREE.TubeGeometry(mastCurve, 12, 0.0042, 10, false)),
      mats.carbonMat,
    );
    pole.castShadow = true;
    this.bodyGroup.add(pole);

    const braceMid = mastCurve.getPoint(0.36);
    const strut = new THREE.Mesh(
      this.trackGeo(
        new THREE.TubeGeometry(
          new THREE.LineCurve3(new THREE.Vector3(baseX + 0.004, baseY + 0.004, -0.045), braceMid),
          6,
          0.0026,
          8,
          false,
        ),
      ),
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

    const head = new THREE.Group();
    const housing = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.048, 0.030, 0.028)),
      mats.darkAnodizedMat,
    );
    housing.position.set(0, 0, 0.016);
    housing.castShadow = true;
    head.add(housing);

    const visor = new THREE.Mesh(
      this.trackGeo(new THREE.BoxGeometry(0.050, 0.004, 0.020)),
      mats.petgMat,
    );
    visor.position.set(0, 0.016, 0.002);
    head.add(visor);

    const ring = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.011, 0.013, 0.012, 18)),
      mats.darkAnodizedMat,
    );
    ring.rotation.x = Math.PI * 0.5;
    ring.position.set(0, 0, -0.001);
    head.add(ring);

    const glass = new THREE.Mesh(
      this.trackGeo(new THREE.CylinderGeometry(0.0085, 0.0085, 0.003, 16)),
      mats.lensGlassMat,
    );
    glass.rotation.x = Math.PI * 0.5;
    glass.position.set(0, 0, -0.0075);
    head.add(glass);

    const led = new THREE.Mesh(
      this.trackGeo(new THREE.SphereGeometry(0.0022, 8, 8)),
      mats.ledAmberMat,
    );
    led.position.set(-0.017, 0.008, 0.001);
    head.add(led);

    this.mastCamNode.add(head);
  }

  /** Updates differential skid-steer wheel spin and subtle coil-spring suspension compliance. */
  public updateDriveAndSuspension(velCmd: VelocityCommand, dt: number): void {
    const accel = dt > 0 ? (velCmd.vx - this.smoothedVx) / Math.max(dt, 0.016) : 0;
    this.smoothedVx += (velCmd.vx - this.smoothedVx) * Math.min(1, dt * 8);

    const speed = Math.abs(velCmd.vx) + Math.abs(velCmd.yawRate) * this.trackHalfWidth;
    this.distanceTraveled += speed * dt;

    // Sprung chassis has inertia: squat pitch and the rolling (heave/jitter/bump) amplitude slew at bounded
    // rates, so a stop/restart never snaps the chassis + wheels by tens of mm in a single frame
    const rollingTarget = Math.min(1, speed / 0.15);
    const squatTarget = THREE.MathUtils.clamp(-accel * 0.010, -0.025, 0.025);
    if (dt > 0) {
      const rollStep = ROVER_ROLLING_FACTOR_RATE * dt;
      const squatStep = ROVER_SQUAT_RATE_RAD_S * dt;
      this.rollingFactor += THREE.MathUtils.clamp(rollingTarget - this.rollingFactor, -rollStep, rollStep);
      this.pitchSquat += THREE.MathUtils.clamp(squatTarget - this.pitchSquat, -squatStep, squatStep);
    } else {
      // Instant re-sync (reset / mode switch): settle straight onto the steady-state pose
      this.rollingFactor = rollingTarget;
      this.pitchSquat = squatTarget;
    }

    for (const w of this.wheels) {
      const wheelLinearV = velCmd.vx + w.sideSign * velCmd.yawRate * this.trackHalfWidth;
      w.spinAngle -= (wheelLinearV / this.wheelRadius) * dt;
    }
    this.applyDrivePose();
  }

  /** Poses chassis heave/squat/roll jitter, wheel spin & swing-arm bump from the current drive state */
  private applyDrivePose(): void {
    const rollingFactor = this.rollingFactor;
    const heave = Math.sin(this.distanceTraveled * 19.0) * 0.0025 * rollingFactor;
    const rollJitter = Math.cos(this.distanceTraveled * 13.0) * 0.006 * rollingFactor;

    this.bodyGroup.position.set(0, this.fixedBodyHeight + heave, 0);
    this.bodyGroup.rotation.set(this.pitchSquat, 0, rollJitter, 'YXZ');

    for (const w of this.wheels) {
      w.wheelSpinGroup.rotation.x = w.spinAngle;
      const bump =
        Math.sin(this.distanceTraveled * 21.0 + w.frontSign * 1.4 + w.sideSign * 0.7) *
        0.005 *
        rollingFactor;
      w.swingArmPivot.position.y = -0.195 + bump;
      w.springMesh.scale.y = 1.0 - bump * 7.5;
    }
  }

  /**
   * Rigid-contact stop: the chassis velocity filter stops with the body (the next restart's acceleration squat is
   * measured from rest, not from the pre-contact speed). The CURRENT pose (squat, rolling amplitude) is kept.
   */
  public haltDrive(): void {
    this.smoothedVx = 0;
  }

  /** Number of drive-state floats written by `getDriveState` (smoothedVx, distance, squat, rolling, 4 wheel spins) */
  public static readonly DRIVE_STATE_LEN = 8;

  /** True while a zero-velocity drive update would still move the chassis (squat/heave relaxing) */
  public hasDriveMotion(eps: number): boolean {
    return Math.abs(this.smoothedVx) > eps || Math.abs(this.pitchSquat) > eps || this.rollingFactor > eps;
  }

  /** Copies the exact drive filter state (zero alloc) for platform motion snapshots */
  public getDriveState(out: Float64Array, offset: number): void {
    out[offset] = this.smoothedVx;
    out[offset + 1] = this.distanceTraveled;
    out[offset + 2] = this.pitchSquat;
    out[offset + 3] = this.rollingFactor;
    for (let i = 0; i < 4; i++) {
      out[offset + 4 + i] = i < this.wheels.length ? this.wheels[i].spinAngle : 0;
    }
  }

  /**
   * Restores (b === null) or linearly blends (a -> b at t) the drive filter state and re-poses the
   * chassis and wheels without integrating any velocity (exact revert / swept collision sampling).
   */
  public setDriveState(a: Float64Array, aOff: number, b: Float64Array | null, bOff: number, t: number): void {
    const src = b ?? a;
    const srcOff = b ? bOff : aOff;
    const w = b ? t : 0;
    this.smoothedVx = a[aOff] + (src[srcOff] - a[aOff]) * w;
    this.distanceTraveled = a[aOff + 1] + (src[srcOff + 1] - a[aOff + 1]) * w;
    this.pitchSquat = a[aOff + 2] + (src[srcOff + 2] - a[aOff + 2]) * w;
    this.rollingFactor = a[aOff + 3] + (src[srcOff + 3] - a[aOff + 3]) * w;
    for (let i = 0; i < this.wheels.length && i < 4; i++) {
      this.wheels[i].spinAngle = a[aOff + 4 + i] + (src[srcOff + 4 + i] - a[aOff + 4 + i]) * w;
    }
    this.applyDrivePose();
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
   * Refreshes ONLY the world matrices `getSolidColliders()` reads directly (body, mast cam node, wheel spin groups).
   * Cheap alternative to a full subtree update for swept collision sampling; the renderer re-syncs every visual
   * mesh before drawing.
   */
  public updateColliderMatrices(): void {
    this.bodyGroup.updateWorldMatrix(true, false);
    this.mastCamNode.updateWorldMatrix(true, false);
    for (let i = 0; i < this.wheels.length; i++) {
      this.wheels[i].wheelSpinGroup.updateWorldMatrix(true, false);
    }
  }

  public setPhysicsEnabled(enabled: boolean): void {
    this.physicsEnabled = enabled;
  }

  /**
   * Emits accurate zero-allocation world-space rigid collision primitives (upper deck,
   * 2020 extrusion chassis frame, battery box, front cam & bumper, camera mast + brace + pod,
   * and 4 knobby wheel + rocker suspension capsules) tagged `rigid: true`.
   */
  public getSolidColliders(out: SolidCollisionPrimitive[] = []): SolidCollisionPrimitive[] {
    if (!this.physicsEnabled) return out;
    const bodyMat = this.bodyGroup.matrixWorld;
    this.bodyGroup.getWorldQuaternion(this.tmpColQuat);
    const bqx = this.tmpColQuat.x;
    const bqy = this.tmpColQuat.y;
    const bqz = this.tmpColQuat.z;
    const bqw = this.tmpColQuat.w;

    // 1. Upper deck, 2020 frame, battery bay, front camera, and tubular brush bumper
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
    this.tmpColA.set(-0.105, 0.036, 0.032).applyMatrix4(bodyMat);
    this.tmpColB.set(mx - 0.010, my - 0.008, mz).applyMatrix4(bodyMat);
    this.rigidMastPrim.a![0] = this.tmpColA.x;
    this.rigidMastPrim.a![1] = this.tmpColA.y;
    this.rigidMastPrim.a![2] = this.tmpColA.z;
    this.rigidMastPrim.b![0] = this.tmpColB.x;
    this.rigidMastPrim.b![1] = this.tmpColB.y;
    this.rigidMastPrim.b![2] = this.tmpColB.z;
    out.push(this.rigidMastPrim);

    const braceMidX = -0.105 + (mx - 0.010 - -0.105) * 0.36;
    const braceMidY = 0.044 + (my - 0.008 - 0.044) * 0.36;
    const braceMidZ = 0.032 + (mz - 0.032) * 0.36;
    this.tmpColA.set(-0.101, 0.036, -0.045).applyMatrix4(bodyMat);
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

    // 3. All 4 knobby tires + rocker swing-arm/hub-motor assemblies
    const halfWheelW = this.wheelWidth * 0.5;
    for (let i = 0; i < this.wheels.length; i++) {
      const w = this.wheels[i];
      const wMat = w.wheelSpinGroup.matrixWorld;
      const wp = this.rigidWheelPrims[i];
      this.tmpColA.set(-halfWheelW, 0, 0).applyMatrix4(wMat);
      this.tmpColB.set(halfWheelW, 0, 0).applyMatrix4(wMat);
      wp.a![0] = this.tmpColA.x;
      wp.a![1] = this.tmpColA.y;
      wp.a![2] = this.tmpColA.z;
      wp.b![0] = this.tmpColB.x;
      wp.b![1] = this.tmpColB.y;
      wp.b![2] = this.tmpColB.z;
      out.push(wp);

      const sp = this.rigidSuspensionPrims[i];
      w.swingArmPivot.getWorldPosition(this.tmpColA);
      w.wheelSpinGroup.getWorldPosition(this.tmpColB);
      sp.a![0] = this.tmpColA.x;
      sp.a![1] = this.tmpColA.y;
      sp.a![2] = this.tmpColA.z;
      sp.b![0] = this.tmpColB.x;
      sp.b![1] = this.tmpColB.y;
      sp.b![2] = this.tmpColB.z;
      out.push(sp);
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
