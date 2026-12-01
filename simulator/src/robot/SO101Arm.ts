import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  SO101_JOINT_NAMES,
  type IPhysicsWorld,
  type SO101JointName,
  type SolidCollisionPrimitive,
  type WorldPose,
} from '../types/sim';
import { attachStlWithFallback, CAD_PATHS } from './cadLoader';
import type { RigidColliderPool } from './RigidCollision';
import { SO101_URDF_JOINTS } from './RobotKinematics';
import type { RobotMaterialLibrary } from './RobotTextures';

/**
 * Photorealistic 5-DOF SO-101 Follower Arm (default #6 gripper removed).
 *
 * Hierarchy & transforms come verbatim from `TheRobotStudio/SO-ARM100`
 * `Simulation/SO101/so101_new_calib.urdf`. Official STL meshes load
 * asynchronously with exact CAD-dimensioned procedural fallbacks active on
 * frame 0 so the arm always renders crisply.
 *
 * Photo-matched visual details layered on top of the CAD structure:
 * - Matte black FDM 3D-printed PLA/PETG layer-line PBR texture
 * - Recessed waffle screw-grid base plate & side bracket fallbacks
 * - Feetech STS3215 servos + gleaming stainless M2.5 horn screws
 * - Waveshare Bus Servo PCB with white JST sockets & yellow pin header on rear
 * - Curved 3-wire red-white-black servo wiring harnesses with C-clips
 * - Procedural "LeRobot" cartoon mascot vinyl sticker on both sides of upper arm
 */

interface KinematicLinkCollider {
  name: string;
  anchor: THREE.Object3D;
  body: RAPIER.RigidBody;
  collider: RAPIER.Collider;
}

export class SO101Arm {
  public readonly group: THREE.Group;
  private readonly urdfRoot: THREE.Group;
  private readonly linkGroups: Record<string, THREE.Group> = {};
  private readonly jointFrames: THREE.Group[] = [];
  private readonly orderedLinkGroups: THREE.Group[] = [];
  private readonly jointPivots: Record<SO101JointName, THREE.Group>;
  private readonly materials: RobotMaterialLibrary;
  private readonly physics?: IPhysicsWorld;
  private readonly kinematicLinks: KinematicLinkCollider[] = [];
  private readonly geometries: THREE.BufferGeometry[] = [];
  private cadLoadedCount = 0;
  private readonly totalCadParts = 13;

  private readonly _tmpPos = new THREE.Vector3();
  private readonly _tmpPosB = new THREE.Vector3();
  private readonly _tmpQuat = new THREE.Quaternion();
  private readonly solidCapsules: Array<{
    id: string;
    a: THREE.Object3D;
    b: THREE.Object3D;
    radius: number;
  }> = [];

  constructor(materials: RobotMaterialLibrary, physics?: IPhysicsWorld) {
    this.materials = materials;
    this.physics = physics;

    this.group = new THREE.Group();
    this.group.name = 'SO101_Arm_Root';

    // Map URDF Z-up (+X forward) -> Three.js Y-up (+X toward hero berry row, +Y up, -Z robot forward)
    this.urdfRoot = new THREE.Group();
    this.urdfRoot.name = 'SO101_URDF_Frame';
    this.urdfRoot.rotation.x = -Math.PI / 2;
    this.group.add(this.urdfRoot);

    // Base link (fixed to arm mount plate)
    const baseLink = new THREE.Group();
    baseLink.name = 'base_link';
    this.urdfRoot.add(baseLink);
    this.linkGroups.base_link = baseLink;

    // Build exact 5-DOF articulated URDF joint chain
    const linkNames = [
      'shoulder_link',
      'upper_arm_link',
      'lower_arm_link',
      'wrist_link',
      'wrist_roll_link',
    ] as const;

    const pivots = {} as Record<SO101JointName, THREE.Group>;
    let parentLink: THREE.Group = baseLink;

    for (let i = 0; i < SO101_URDF_JOINTS.length; i++) {
      const spec = SO101_URDF_JOINTS[i];

      const jointFrame = new THREE.Group();
      jointFrame.name = `joint_frame_${spec.name}`;
      jointFrame.position.set(spec.xyz[0], spec.xyz[1], spec.xyz[2]);
      jointFrame.rotation.set(spec.rpy[0], spec.rpy[1], spec.rpy[2], 'ZYX');
      parentLink.add(jointFrame);
      this.jointFrames.push(jointFrame);

      const pivot = new THREE.Group();
      pivot.name = `joint_pivot_${spec.name}`;
      jointFrame.add(pivot);
      pivots[spec.name] = pivot;

      const childLink = new THREE.Group();
      childLink.name = linkNames[i];
      pivot.add(childLink);
      this.linkGroups[linkNames[i]] = childLink;
      this.orderedLinkGroups.push(childLink);

      parentLink = childLink;
    }

    this.jointPivots = pivots;

    // Populate CAD meshes, procedural fallbacks, decals, hardware & wiring harnesses
    this.buildBaseLink(this.linkGroups.base_link);
    this.buildShoulderLink(this.linkGroups.shoulder_link);
    this.buildUpperArmLink(this.linkGroups.upper_arm_link);
    this.buildLowerArmLink(this.linkGroups.lower_arm_link);
    this.buildWristLink(this.linkGroups.wrist_link);
    this.buildWristRollHub(this.linkGroups.wrist_roll_link);

    // Register Rapier3D kinematic bodies for physical cane/foliage deflection
    this.initPhysicsColliders();
    // Register exact world-space solid collision capsules for zero-clipping leaf parting
    this.initSolidCapsuleAnchors();
  }

  private initSolidCapsuleAnchors(): void {
    const addCap = (
      id: string,
      parent: THREE.Group,
      aLocal: [number, number, number],
      bLocal: [number, number, number],
      radius: number,
    ): void => {
      const a = new THREE.Object3D();
      a.position.set(aLocal[0], aLocal[1], aLocal[2]);
      const b = new THREE.Object3D();
      b.position.set(bLocal[0], bLocal[1], bLocal[2]);
      parent.add(a, b);
      this.solidCapsules.push({ id, a, b, radius });
    };

    addCap('so101_base', this.linkGroups.base_link, [0.018, 0, 0.006], [0.018, 0, 0.068], 0.048);
    addCap('so101_shoulder', this.linkGroups.shoulder_link, [-0.030, 0, -0.052], [-0.030, 0, 0.022], 0.028);
    addCap('so101_upper_arm', this.linkGroups.upper_arm_link, [0.0, 0.0, 0.018], [-0.114, -0.026, 0.018], 0.020);
    addCap('so101_lower_arm', this.linkGroups.lower_arm_link, [0.0, 0.0, 0.018], [-0.134, 0.005, 0.018], 0.019);
    addCap('so101_wrist', this.linkGroups.wrist_link, [0.0, -0.004, 0.018], [0.0, -0.060, 0.022], 0.022);
  }

  /** Fast spine-only world-matrix update (updates 5 joints + 10 collider anchors; skips ~100 visual meshes!) */
  public updateColliderMatrices(): void {
    this.group.updateMatrix();
    if (this.group.parent) {
      this.group.matrixWorld.multiplyMatrices(this.group.parent.matrixWorld, this.group.matrix);
    } else {
      this.group.matrixWorld.copy(this.group.matrix);
    }
    this.urdfRoot.updateMatrix();
    this.urdfRoot.matrixWorld.multiplyMatrices(this.group.matrixWorld, this.urdfRoot.matrix);
    const base = this.linkGroups.base_link;
    base.updateMatrix();
    base.matrixWorld.multiplyMatrices(this.urdfRoot.matrixWorld, base.matrix);

    let parentMat = base.matrixWorld;
    for (let i = 0; i < SO101_JOINT_NAMES.length; i++) {
      const jf = this.jointFrames[i];
      jf.updateMatrix();
      jf.matrixWorld.multiplyMatrices(parentMat, jf.matrix);

      const pv = this.jointPivots[SO101_JOINT_NAMES[i]];
      pv.updateMatrix();
      pv.matrixWorld.multiplyMatrices(jf.matrixWorld, pv.matrix);

      const lk = this.orderedLinkGroups[i];
      lk.updateMatrix();
      lk.matrixWorld.multiplyMatrices(pv.matrixWorld, lk.matrix);
      parentMat = lk.matrixWorld;
    }

    for (let i = 0; i < this.solidCapsules.length; i++) {
      const c = this.solidCapsules[i];
      const pMat = c.a.parent!.matrixWorld;
      c.a.updateMatrix();
      c.a.matrixWorld.multiplyMatrices(pMat, c.a.matrix);
      c.b.updateMatrix();
      c.b.matrixWorld.multiplyMatrices(pMat, c.b.matrix);
    }
  }

  public getSolidColliders(): SolidCollisionPrimitive[] {
    this.group.updateWorldMatrix(true, true);
    const out: SolidCollisionPrimitive[] = [];
    for (const c of this.solidCapsules) {
      c.a.getWorldPosition(this._tmpPos);
      c.b.getWorldPosition(this._tmpPosB);
      out.push({
        id: c.id,
        kind: 'capsule',
        role: 'arm',
        a: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
        b: [this._tmpPosB.x, this._tmpPosB.y, this._tmpPosB.z],
        radius: c.radius,
      });
    }
    return out;
  }

  /** Zero-allocation rigid collision primitive filler for fast arm sweep/bisection */
  public fillRigidPrimitives(pool: RigidColliderPool, skipMatrixUpdate = false): void {
    if (!skipMatrixUpdate) {
      this.updateColliderMatrices();
    }
    for (let i = 0; i < this.solidCapsules.length; i++) {
      const c = this.solidCapsules[i];
      pool.pushCapsuleElems(c.id, 'arm', -1, c.a.matrixWorld.elements, c.b.matrixWorld.elements, c.radius);
    }
  }

  private trackGeom<T extends THREE.BufferGeometry>(g: T): T {
    this.geometries.push(g);
    return g;
  }

  private addStlPart(
    parent: THREE.Object3D,
    url: string,
    material: THREE.Material,
    xyz: [number, number, number],
    rpy: [number, number, number],
    fallback?: THREE.Object3D,
  ): void {
    void attachStlWithFallback({
      url,
      parent,
      material,
      fallback,
      position: xyz,
      rpy,
      onLoaded: () => {
        this.cadLoadedCount++;
      },
    });
  }

  /** Helper: route a realistic 3-conductor Red / White / Black servo cable along control points */
  private addRibbonCable(
    parent: THREE.Object3D,
    points: THREE.Vector3[],
    spreadAxis: THREE.Vector3,
    radius = 0.0009,
  ): void {
    const specs: Array<{ offset: number; mat: THREE.Material }> = [
      { offset: -radius * 2.05, mat: this.materials.wireRed },
      { offset: 0, mat: this.materials.wireWhite },
      { offset: radius * 2.05, mat: this.materials.wireBlack },
    ];
    const axisNorm = spreadAxis.clone().normalize();
    for (const s of specs) {
      const shifted = points.map((p) => p.clone().addScaledVector(axisNorm, s.offset));
      const curve = new THREE.CatmullRomCurve3(shifted);
      const geom = this.trackGeom(new THREE.TubeGeometry(curve, 18, radius, 6, false));
      const mesh = new THREE.Mesh(geom, s.mat);
      mesh.castShadow = true;
      parent.add(mesh);
    }
  }

  /** Helper: 4 stainless steel M2.5 horn screws in circular boss pattern (visible in Photo 1 & 2) */
  private addHornScrewRing(
    parent: THREE.Object3D,
    center: [number, number, number],
    normalAxis: 'x' | 'y' | 'z',
    ringRadius = 0.0072,
  ): void {
    const screwGeom = this.trackGeom(new THREE.CylinderGeometry(0.0017, 0.0017, 0.0018, 10));
    if (normalAxis === 'x') screwGeom.rotateZ(Math.PI / 2);
    else if (normalAxis === 'z') screwGeom.rotateX(Math.PI / 2);

    const angles = [Math.PI * 0.25, Math.PI * 0.75, Math.PI * 1.25, Math.PI * 1.75];
    for (const a of angles) {
      const m = new THREE.Mesh(screwGeom, this.materials.stainlessBolt);
      const u = Math.cos(a) * ringRadius;
      const v = Math.sin(a) * ringRadius;
      if (normalAxis === 'z') m.position.set(center[0] + u, center[1] + v, center[2]);
      else if (normalAxis === 'y') m.position.set(center[0] + u, center[1], center[2] + v);
      else m.position.set(center[0], center[1] + u, center[2] + v);
      parent.add(m);
    }
  }

  private buildBaseLink(link: THREE.Group): void {
    // Procedural fallback matching the hexagonal waffle-grid SO-101 base in Photo 1 & 2
    const fallback = new THREE.Group();
    const plateGeom = this.trackGeom(new THREE.CylinderGeometry(0.056, 0.058, 0.016, 6));
    plateGeom.rotateX(Math.PI / 2);
    const plate = new THREE.Mesh(plateGeom, this.materials.so101GridBracket);
    plate.position.set(0.018, 0, 0.008);
    plate.castShadow = true;
    plate.receiveShadow = true;
    fallback.add(plate);

    const turretGeom = this.trackGeom(new THREE.BoxGeometry(0.064, 0.048, 0.056));
    const turret = new THREE.Mesh(turretGeom, this.materials.so101BlackPLA);
    turret.position.set(0.016, 0, 0.04);
    turret.castShadow = true;
    turret.receiveShadow = true;
    fallback.add(turret);
    link.add(fallback);

    // Official URDF parts for base_link
    this.addStlPart(
      link,
      CAD_PATHS.so101.base,
      this.materials.so101BlackPLA,
      [-0.00636471, -8.97657e-9, -0.0024],
      [Math.PI / 2, 0, Math.PI / 2],
      fallback,
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.baseMotorHolder,
      this.materials.so101BlackPLA,
      [-0.00636471, -9.94414e-5, -0.0024],
      [Math.PI / 2, 0, Math.PI / 2],
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.sts3215,
      this.materials.servoHousingDark,
      [0.0263353, -8.97657e-9, 0.0437],
      [0, 0, 0],
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.wavesharePlate,
      this.materials.so101BlackPLA,
      [-0.0309827, -0.000199441, 0.0474],
      [Math.PI / 2, 0, Math.PI / 2],
    );

    // Always-visible Waveshare Bus Servo Controller PCB detail on back of base (Photo 1 & 2!)
    const pcbGeom = this.trackGeom(new THREE.BoxGeometry(0.0025, 0.042, 0.036));
    const pcb = new THREE.Mesh(pcbGeom, this.materials.pcbBoard);
    pcb.position.set(-0.033, 0, 0.048);
    pcb.castShadow = true;
    link.add(pcb);

    // White JST servo bus sockets + yellow pin header visible on back in Photo 1 & 2
    const jstGeom = this.trackGeom(new THREE.BoxGeometry(0.006, 0.011, 0.008));
    for (const yOff of [-0.011, 0.011]) {
      const jst = new THREE.Mesh(jstGeom, this.materials.jstWhitePlastic);
      jst.position.set(-0.036, yOff, 0.056);
      link.add(jst);
    }
    const headerGeom = this.trackGeom(new THREE.BoxGeometry(0.007, 0.014, 0.006));
    const header = new THREE.Mesh(headerGeom, this.materials.pinHeaderYellow);
    header.position.set(-0.036, 0.0, 0.038);
    link.add(header);

    // Signature rear curved red-white-black ribbon loop from Waveshare PCB into base servo (Photo 1!)
    this.addRibbonCable(
      link,
      [
        new THREE.Vector3(-0.037, 0.011, 0.056),
        new THREE.Vector3(-0.054, 0.014, 0.048),
        new THREE.Vector3(-0.055, 0.012, 0.028),
        new THREE.Vector3(-0.036, 0.008, 0.022),
      ],
      new THREE.Vector3(0, 1, 0),
      0.00085,
    );

    // Corner mounting bolts fixing SO-101 base onto mobile platform deck
    const cornerBoltGeom = this.trackGeom(new THREE.CylinderGeometry(0.0022, 0.0022, 0.003, 10));
    cornerBoltGeom.rotateX(Math.PI / 2);
    const corners: Array<[number, number]> = [
      [-0.012, -0.042],
      [-0.012, 0.042],
      [0.054, -0.034],
      [0.054, 0.034],
    ];
    for (const [cx, cy] of corners) {
      const b = new THREE.Mesh(cornerBoltGeom, this.materials.stainlessBolt);
      b.position.set(cx, cy, 0.0155);
      link.add(b);
    }
  }

  private buildShoulderLink(link: THREE.Group): void {
    const fallback = new THREE.Group();
    const uBracketGeom = this.trackGeom(new THREE.BoxGeometry(0.052, 0.044, 0.072));
    const uBracket = new THREE.Mesh(uBracketGeom, this.materials.so101GridBracket);
    uBracket.position.set(-0.030, 0, -0.022);
    uBracket.castShadow = true;
    fallback.add(uBracket);
    link.add(fallback);

    this.addStlPart(
      link,
      CAD_PATHS.so101.rotationPitch,
      this.materials.so101BlackPLA,
      [0.0122008, 2.22413e-5, 0.0464],
      [-Math.PI / 2, 0, 0],
      fallback,
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.motorHolderBase,
      this.materials.so101BlackPLA,
      [-0.0675992, -0.000177759, 0.0158499],
      [Math.PI / 2, -Math.PI / 2, 0],
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.sts3215,
      this.materials.servoHousingDark,
      [-0.0303992, 0.000422241, -0.0417],
      [Math.PI / 2, Math.PI / 2, 0],
    );

    // Shoulder service cable loop sweeping cleanly from pan turret up to shoulder_lift motor (Photo 2!)
    this.addRibbonCable(
      link,
      [
        new THREE.Vector3(0.006, 0.024, 0.018),
        new THREE.Vector3(-0.014, 0.036, -0.005),
        new THREE.Vector3(-0.026, 0.033, -0.036),
        new THREE.Vector3(-0.030, 0.022, -0.052),
      ],
      new THREE.Vector3(1, 0, 0),
      0.0009,
    );
  }

  private buildUpperArmLink(link: THREE.Group): void {
    const fallback = new THREE.Group();
    const beamGeom = this.trackGeom(new THREE.BoxGeometry(0.132, 0.024, 0.048));
    const beam = new THREE.Mesh(beamGeom, this.materials.so101BlackPLA);
    beam.position.set(-0.058, 0.0, 0.018);
    beam.castShadow = true;
    beam.receiveShadow = true;
    fallback.add(beam);
    link.add(fallback);

    this.addStlPart(
      link,
      CAD_PATHS.so101.upperArm,
      this.materials.so101BlackPLA,
      [-0.065085, 0.012, 0.0182],
      [Math.PI, 0, 0],
      fallback,
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.sts3215,
      this.materials.servoHousingDark,
      [-0.11257, -0.0155, 0.0187],
      [-Math.PI, 0, -Math.PI / 2],
    );

    // Signature "LeRobot" cartoon mascot decal sticker on BOTH outer flat faces of upper arm (Photo 1!)
    // Verified mid-beam wall bounds: x=[-0.085..-0.025], y=[-0.012..+0.012], z=[-0.0135, +0.0538]
    const stickerGeom = this.trackGeom(new THREE.PlaneGeometry(0.072, 0.0225));

    // Right side face (`-Z` in upper_arm_link -> faces hero camera `+Z` when arm faces berry row!)
    // Flipped 180 deg in-plane (rotation.z = PI) so mascot badge is upper-left & "LeRobot" reads right-side-up!
    const stickerRight = new THREE.Mesh(stickerGeom, this.materials.lerobotSticker);
    stickerRight.position.set(-0.056, 0.0, -0.0142);
    stickerRight.rotation.set(0, Math.PI, Math.PI);
    link.add(stickerRight);

    // Left side face (`+Z` in upper_arm_link -> visible from opposite angle, also right-side-up)
    const stickerLeft = new THREE.Mesh(stickerGeom, this.materials.lerobotSticker);
    stickerLeft.position.set(-0.056, 0.0, 0.0545);
    stickerLeft.rotation.set(0, 0, Math.PI);
    link.add(stickerLeft);

    // 4x stainless steel horn screws on shoulder & elbow bosses
    this.addHornScrewRing(link, [0, 0, -0.0138], 'z', 0.0074);
    this.addHornScrewRing(link, [-0.11257, -0.028, -0.0138], 'z', 0.0074);

    // Routed red-white-black servo bus harness along upper arm side edge (matches Photo 2!)
    this.addRibbonCable(
      link,
      [
        new THREE.Vector3(-0.008, -0.014, 0.048),
        new THREE.Vector3(-0.038, -0.016, 0.056),
        new THREE.Vector3(-0.076, -0.016, 0.056),
        new THREE.Vector3(-0.108, -0.022, 0.050),
        new THREE.Vector3(-0.126, -0.032, 0.036),
      ],
      new THREE.Vector3(0, 1, 0),
      0.0009,
    );

    // 3D-printed cable guide C-clips holding the harness neatly against upper arm
    const clipGeom = this.trackGeom(new THREE.BoxGeometry(0.007, 0.006, 0.006));
    for (const cx of [-0.038, -0.076]) {
      const clip = new THREE.Mesh(clipGeom, this.materials.so101BlackPLA);
      clip.position.set(cx, -0.015, 0.055);
      link.add(clip);
    }
  }

  private buildLowerArmLink(link: THREE.Group): void {
    const fallback = new THREE.Group();
    const beamGeom = this.trackGeom(new THREE.BoxGeometry(0.138, 0.024, 0.046));
    const beam = new THREE.Mesh(beamGeom, this.materials.so101BlackPLA);
    beam.position.set(-0.066, 0.0, 0.018);
    beam.castShadow = true;
    beam.receiveShadow = true;
    fallback.add(beam);
    link.add(fallback);

    this.addStlPart(
      link,
      CAD_PATHS.so101.underArm,
      this.materials.so101BlackPLA,
      [-0.0648499, -0.032, 0.0182],
      [Math.PI, 0, 0],
      fallback,
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.motorHolderWrist,
      this.materials.so101BlackPLA,
      [-0.0648499, -0.032, 0.018],
      [-Math.PI, 0, 0],
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.sts3215,
      this.materials.servoHousingDark,
      [-0.1224, 0.0052, 0.0187],
      [-Math.PI, 0, -Math.PI],
    );

    // Stainless steel horn screws on wrist_flex boss
    this.addHornScrewRing(link, [-0.1349, 0.0052, -0.0124], 'z', 0.0072);

    // Routed red-white-black servo harness + elbow service loop along forearm (Photo 2!)
    this.addRibbonCable(
      link,
      [
        new THREE.Vector3(0.010, -0.014, 0.044),
        new THREE.Vector3(-0.006, -0.024, 0.056),
        new THREE.Vector3(-0.045, -0.016, 0.054),
        new THREE.Vector3(-0.095, -0.012, 0.054),
        new THREE.Vector3(-0.128, 0.002, 0.046),
        new THREE.Vector3(-0.142, 0.014, 0.030),
      ],
      new THREE.Vector3(0, 1, 0),
      0.0009,
    );

    const clipGeom = this.trackGeom(new THREE.BoxGeometry(0.007, 0.006, 0.006));
    for (const cx of [-0.045, -0.095]) {
      const clip = new THREE.Mesh(clipGeom, this.materials.so101BlackPLA);
      clip.position.set(cx, -0.014, 0.053);
      link.add(clip);
    }
  }

  private buildWristLink(link: THREE.Group): void {
    const fallback = new THREE.Group();
    const housingGeom = this.trackGeom(new THREE.BoxGeometry(0.038, 0.056, 0.044));
    const housing = new THREE.Mesh(housingGeom, this.materials.so101BlackPLA);
    housing.position.set(0, -0.032, 0.020);
    housing.castShadow = true;
    fallback.add(housing);
    link.add(fallback);

    this.addStlPart(
      link,
      CAD_PATHS.so101.wristRollPitch,
      this.materials.so101BlackPLA,
      [0, -0.028, 0.0181],
      [-Math.PI / 2, -Math.PI / 2, 0],
      fallback,
    );
    this.addStlPart(
      link,
      CAD_PATHS.so101.sts3215NoHorn,
      this.materials.servoHousingDark,
      [0, -0.0424, 0.0306],
      [Math.PI / 2, Math.PI / 2, 0],
    );

    // Classic upright wrist service loop visible in Photo 1!
    this.addRibbonCable(
      link,
      [
        new THREE.Vector3(0.016, -0.008, 0.032),
        new THREE.Vector3(0.028, -0.022, 0.052),
        new THREE.Vector3(0.020, -0.046, 0.054),
        new THREE.Vector3(0.008, -0.056, 0.036),
      ],
      new THREE.Vector3(1, 0, 0),
      0.00085,
    );
  }

  private buildWristRollHub(link: THREE.Group): void {
    // Anodized metal STS3215 wrist_roll output horn disk where WristAdapter bolts on
    const hornGeom = this.trackGeom(new THREE.CylinderGeometry(0.0125, 0.0125, 0.004, 24));
    hornGeom.rotateX(Math.PI / 2);
    const horn = new THREE.Mesh(hornGeom, this.materials.servoHornMetal);
    horn.position.set(0, 0, -0.001);
    link.add(horn);

    // Center brass output spline screw
    const splineGeom = this.trackGeom(new THREE.CylinderGeometry(0.0032, 0.0032, 0.0048, 12));
    splineGeom.rotateX(Math.PI / 2);
    const spline = new THREE.Mesh(splineGeom, this.materials.brassAccent);
    spline.position.set(0, 0, -0.0015);
    link.add(spline);
  }

  private initPhysicsColliders(): void {
    if (!this.physics || !this.physics.ready) return;

    const specs: Array<{
      name: string;
      parent: THREE.Group;
      offset: [number, number, number];
      halfExtents: [number, number, number];
    }> = [
      {
        name: 'base',
        parent: this.linkGroups.base_link,
        offset: [0.018, 0, 0.035],
        halfExtents: [0.048, 0.044, 0.036],
      },
      {
        name: 'shoulder',
        parent: this.linkGroups.shoulder_link,
        offset: [-0.030, 0, -0.015],
        halfExtents: [0.028, 0.025, 0.038],
      },
      {
        name: 'upper_arm',
        parent: this.linkGroups.upper_arm_link,
        offset: [-0.058, 0, 0.018],
        halfExtents: [0.062, 0.015, 0.028],
      },
      {
        name: 'lower_arm',
        parent: this.linkGroups.lower_arm_link,
        offset: [-0.066, 0, 0.018],
        halfExtents: [0.068, 0.015, 0.026],
      },
      {
        name: 'wrist',
        parent: this.linkGroups.wrist_link,
        offset: [0, -0.032, 0.020],
        halfExtents: [0.022, 0.030, 0.024],
      },
    ];

    const R = this.physics.rapier;
    const world = this.physics.world;

    for (const s of specs) {
      const anchor = new THREE.Object3D();
      anchor.position.set(s.offset[0], s.offset[1], s.offset[2]);
      s.parent.add(anchor);

      const rbDesc = R.RigidBodyDesc.kinematicPositionBased();
      const body = world.createRigidBody(rbDesc);

      const colDesc = R.ColliderDesc.cuboid(s.halfExtents[0], s.halfExtents[1], s.halfExtents[2])
        .setCollisionGroups(DefaultCollisionMasks.robotArm)
        .setFriction(0.55)
        .setRestitution(0.08);
      const collider = world.createCollider(colDesc, body);

      this.physics.registerColliderTag(collider.handle, {
        kind: 'robot_arm',
        id: 'so101',
        subId: s.name,
      });

      this.kinematicLinks.push({ name: s.name, anchor, body, collider });
    }
  }

  public setJointAngles(angles: Record<SO101JointName, number>): void {
    for (const name of SO101_JOINT_NAMES) {
      this.jointPivots[name].rotation.z = angles[name];
    }
  }

  public getWristMountGroup(): THREE.Group {
    return this.linkGroups.wrist_roll_link;
  }

  public getWristMountWorldPose(out?: WorldPose): WorldPose {
    const wrist = this.linkGroups.wrist_roll_link;
    wrist.updateWorldMatrix(true, false);
    const position = out ? out.position : new THREE.Vector3();
    const quaternion = out ? out.quaternion : new THREE.Quaternion();
    wrist.getWorldPosition(position);
    wrist.getWorldQuaternion(quaternion);
    return { position, quaternion };
  }

  public syncPhysics(): void {
    if (!this.physics || !this.physics.ready) return;
    if (this.kinematicLinks.length === 0) {
      this.initPhysicsColliders();
    }
    if (this.kinematicLinks.length === 0) return;
    this.group.updateWorldMatrix(true, true);

    for (const kl of this.kinematicLinks) {
      kl.anchor.getWorldPosition(this._tmpPos);
      kl.anchor.getWorldQuaternion(this._tmpQuat);
      kl.body.setNextKinematicTranslation({
        x: this._tmpPos.x,
        y: this._tmpPos.y,
        z: this._tmpPos.z,
      });
      kl.body.setNextKinematicRotation({
        x: this._tmpQuat.x,
        y: this._tmpQuat.y,
        z: this._tmpQuat.z,
        w: this._tmpQuat.w,
      });
    }
  }

  /** Approximate arm link contact load (0..1) from Rapier3D collisions against canes/obstacles */
  public queryArmContactLoad(): number {
    if (!this.physics || !this.physics.ready) return 0;
    let totalForce = 0;
    for (const kl of this.kinematicLinks) {
      const contacts = this.physics.getContactsForCollider(kl.collider.handle);
      for (const c of contacts) totalForce += c.estimatedForceN;
    }
    return Math.min(1, totalForce / 8.0);
  }

  public isCadLoaded(): boolean {
    return this.cadLoadedCount >= 4;
  }

  public getCadProgress(): { loaded: number; total: number } {
    return { loaded: this.cadLoadedCount, total: this.totalCadParts };
  }

  public dispose(): void {
    if (this.physics && this.physics.ready) {
      for (const kl of this.kinematicLinks) {
        this.physics.removeRigidBody(kl.body);
      }
    }
    this.kinematicLinks.length = 0;
    for (const g of this.geometries) g.dispose();
    this.geometries.length = 0;
  }
}
