import * as THREE from 'three';
import type { SolidCollisionPrimitive, WorldPose } from '../types/sim';
import { attachStlWithFallback, CAD_PATHS } from './cadLoader';
import type { RigidColliderPool } from './RigidCollision';
import type { RobotMaterialLibrary } from './RobotTextures';

/**
 * SO-101 to Pollen Robotics Amazing Hand Flanged Wrist Adapter +
 * Integrated Eye-in-Hand Wrist Camera Cowl + LED Work-Light.
 *
 * Mounts directly onto SO-101 `wrist_roll` horn frame (where `-Z` points
 * outward along the arm, `+X` points dorsal/up at q=0, `+Y` points forward).
 *
 * Includes:
 * - Official Pollen Robotics `SO-ARM_Interface.stl` + `r_wrist_interface.stl`
 *   (with precision CAD-dimensioned procedural fallback flange)
 * - 4x stainless steel M2.5 socket-head horn bolts + cable pass-through grommet
 * - Routed 3-wire red-white-black Amazing Hand bus cable loop
 * - Integrated dorsal wrist-camera mount cowl + anti-reflective glass lens
 *   aimed past the palm directly toward the Amazing Hand fingertips (~0.18 m)
 * - Optional LED work-light ring (`THREE.SpotLight` + emissive diffuser)
 */

export interface OpticalBasis {
  origin: THREE.Vector3;
  forward: THREE.Vector3;
  right: THREE.Vector3;
  up: THREE.Vector3;
}

export const WRIST_ADAPTER_LENGTH_M = 0.026;

export class WristAdapter {
  public readonly group: THREE.Group;
  private readonly handMountGroup: THREE.Group;
  private readonly wristCameraMount: THREE.Object3D;
  private readonly spotLight: THREE.SpotLight;
  private readonly spotTarget: THREE.Object3D;
  private readonly ledRingMesh: THREE.Mesh;
  private readonly materials: RobotMaterialLibrary;
  private ledOn = false;
  private cadMeshCount = 0;
  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly _tmpA = new THREE.Vector3();
  private readonly _tmpB = new THREE.Vector3();
  private readonly collarA: THREE.Object3D;
  private readonly collarB: THREE.Object3D;
  private readonly camRiserA: THREE.Object3D;
  private readonly camRiserB: THREE.Object3D;
  private readonly camBridgeB: THREE.Object3D;
  private readonly camPodA: THREE.Object3D;
  private readonly camPodB: THREE.Object3D;

  constructor(materials: RobotMaterialLibrary) {
    this.materials = materials;
    this.group = new THREE.Group();
    this.group.name = 'SO101_AmazingHand_WristAdapter';

    // 1. Flanged Adapter Body (official SO-ARM_Interface.stl + procedural stand-off flange)
    this.buildAdapterFlange();

    // 2. 4x Stainless Steel M2.5 Mounting Bolts on SO-101 wrist_roll horn
    this.buildHornBolts();

    // 3. Cable Pass-Through Grommet + Red/White/Black Hand Servo Bus Cable
    this.buildCableHarness();

    // 4. Dorsal Wrist Camera Cowl + Optical Lens + LED Work-Light Ring
    const { camMount, spotLight, spotTarget, ledRing } = this.buildWristCameraAndLed();
    this.wristCameraMount = camMount;
    this.spotLight = spotLight;
    this.spotTarget = spotTarget;
    this.ledRingMesh = ledRing;

    // 5. Amazing Hand mounting socket (`r_wrist_interface` base sits at z = -0.026,
    //    rotated Ry(PI) so AmazingHand +Z extends outward along arm `-Z` and
    //    AmazingHand +X (palm side) faces `-X` of wrist_roll = downward toward berries!)
    this.handMountGroup = new THREE.Group();
    this.handMountGroup.name = 'AmazingHand_MountSocket';
    this.handMountGroup.position.set(0, 0, -WRIST_ADAPTER_LENGTH_M);
    this.handMountGroup.rotation.set(0, Math.PI, 0);
    this.group.add(this.handMountGroup);

    // Solid collision capsule anchors for wrist flange, full dorsal camera bridge arch & camera pod (zero leaf clipping!)
    this.collarA = new THREE.Object3D();
    this.collarA.position.set(0, 0, -0.002);
    this.collarB = new THREE.Object3D();
    this.collarB.position.set(0, 0, -0.030);
    this.camRiserA = new THREE.Object3D();
    this.camRiserA.position.set(0.016, 0, -0.014);
    this.camRiserB = new THREE.Object3D();
    this.camRiserB.position.set(0.048, 0, -0.032);
    this.camBridgeB = new THREE.Object3D();
    this.camBridgeB.position.set(0.051, 0, -0.118);
    this.camPodA = new THREE.Object3D();
    this.camPodA.position.set(0.051, 0, -0.116);
    this.camPodB = new THREE.Object3D();
    this.camPodB.position.set(0.051, 0, -0.138);
    this.group.add(
      this.collarA,
      this.collarB,
      this.camRiserA,
      this.camRiserB,
      this.camBridgeB,
      this.camPodA,
      this.camPodB,
    );
  }

  public getSolidColliders(): SolidCollisionPrimitive[] {
    this.group.updateWorldMatrix(true, true);
    this.collarA.getWorldPosition(this._tmpA);
    this.collarB.getWorldPosition(this._tmpB);
    const collar: SolidCollisionPrimitive = {
      id: 'wrist_adapter_collar',
      kind: 'capsule',
      role: 'arm',
      a: [this._tmpA.x, this._tmpA.y, this._tmpA.z],
      b: [this._tmpB.x, this._tmpB.y, this._tmpB.z],
      radius: 0.029,
    };

    this.camRiserA.getWorldPosition(this._tmpA);
    this.camRiserB.getWorldPosition(this._tmpB);
    const camRiser: SolidCollisionPrimitive = {
      id: 'wrist_cam_riser',
      kind: 'capsule',
      role: 'wrist_cam',
      a: [this._tmpA.x, this._tmpA.y, this._tmpA.z],
      b: [this._tmpB.x, this._tmpB.y, this._tmpB.z],
      radius: 0.016,
    };

    this.camRiserB.getWorldPosition(this._tmpA);
    this.camBridgeB.getWorldPosition(this._tmpB);
    const camBridge: SolidCollisionPrimitive = {
      id: 'wrist_cam_bridge',
      kind: 'capsule',
      role: 'wrist_cam',
      a: [this._tmpA.x, this._tmpA.y, this._tmpA.z],
      b: [this._tmpB.x, this._tmpB.y, this._tmpB.z],
      radius: 0.015,
    };

    this.camPodA.getWorldPosition(this._tmpA);
    this.camPodB.getWorldPosition(this._tmpB);
    const camPod: SolidCollisionPrimitive = {
      id: 'wrist_cam_pod',
      kind: 'capsule',
      role: 'wrist_cam',
      a: [this._tmpA.x, this._tmpA.y, this._tmpA.z],
      b: [this._tmpB.x, this._tmpB.y, this._tmpB.z],
      radius: 0.021,
    };
    return [collar, camRiser, camBridge, camPod];
  }

  /** Fast spine-only world-matrix update (updates adapter + handMount + 7 collider anchors only) */
  public updateColliderMatrices(): void {
    this.group.updateMatrix();
    if (this.group.parent) {
      this.group.matrixWorld.multiplyMatrices(this.group.parent.matrixWorld, this.group.matrix);
    } else {
      this.group.matrixWorld.copy(this.group.matrix);
    }
    const gMat = this.group.matrixWorld;
    this.handMountGroup.updateMatrix();
    this.handMountGroup.matrixWorld.multiplyMatrices(gMat, this.handMountGroup.matrix);
    this.collarA.updateMatrix();
    this.collarA.matrixWorld.multiplyMatrices(gMat, this.collarA.matrix);
    this.collarB.updateMatrix();
    this.collarB.matrixWorld.multiplyMatrices(gMat, this.collarB.matrix);
    this.camRiserA.updateMatrix();
    this.camRiserA.matrixWorld.multiplyMatrices(gMat, this.camRiserA.matrix);
    this.camRiserB.updateMatrix();
    this.camRiserB.matrixWorld.multiplyMatrices(gMat, this.camRiserB.matrix);
    this.camBridgeB.updateMatrix();
    this.camBridgeB.matrixWorld.multiplyMatrices(gMat, this.camBridgeB.matrix);
    this.camPodA.updateMatrix();
    this.camPodA.matrixWorld.multiplyMatrices(gMat, this.camPodA.matrix);
    this.camPodB.updateMatrix();
    this.camPodB.matrixWorld.multiplyMatrices(gMat, this.camPodB.matrix);
  }

  /** Zero-allocation rigid collision primitive filler for fast arm sweep/bisection */
  public fillRigidPrimitives(pool: RigidColliderPool, skipMatrixUpdate = false): void {
    if (!skipMatrixUpdate) {
      this.updateColliderMatrices();
    }
    // Element-array pushes (no per-call double boxing in the per-sub-step refresh)
    const collarA = this.collarA.matrixWorld.elements;
    const collarB = this.collarB.matrixWorld.elements;
    const riserA = this.camRiserA.matrixWorld.elements;
    const riserB = this.camRiserB.matrixWorld.elements;
    pool.pushCapsuleElems('wrist_adapter_collar', 'arm', -1, collarA, collarB, 0.029);
    pool.pushCapsuleElems('wrist_cam_riser', 'wrist_cam', -1, riserA, riserB, 0.016);
    pool.pushCapsuleElems('wrist_cam_bridge', 'wrist_cam', -1, riserB, this.camBridgeB.matrixWorld.elements, 0.015);
    const podA = this.camPodA.matrixWorld.elements;
    pool.pushCapsuleElems('wrist_cam_pod', 'wrist_cam', -1, podA, this.camPodB.matrixWorld.elements, 0.021);
  }

  private trackGeom<T extends THREE.BufferGeometry>(g: T): T {
    this.geometries.push(g);
    return g;
  }

  private buildAdapterFlange(): void {
    // Procedural fallback + permanent structural stand-off collar so there is never a gap
    const fallbackGroup = new THREE.Group();

    // Circular base flange bolting flush to SO-101 wrist_roll servo horn
    const baseDiskGeom = this.trackGeom(new THREE.CylinderGeometry(0.021, 0.022, 0.008, 28));
    baseDiskGeom.rotateX(Math.PI / 2);
    const baseDisk = new THREE.Mesh(baseDiskGeom, this.materials.so101BlackPLA);
    baseDisk.position.set(0, 0, -0.004);
    baseDisk.castShadow = true;
    baseDisk.receiveShadow = true;
    fallbackGroup.add(baseDisk);

    // Tapered transition bridge from SO-101 circular horn to Amazing Hand oval wrist socket
    const bridgeGeom = this.trackGeom(new THREE.CylinderGeometry(0.025, 0.021, 0.018, 24));
    bridgeGeom.rotateX(Math.PI / 2);
    bridgeGeom.scale(0.92, 1.18, 1.0);
    const bridge = new THREE.Mesh(bridgeGeom, this.materials.so101BlackPLA);
    bridge.position.set(0, 0, -0.017);
    bridge.castShadow = true;
    bridge.receiveShadow = true;
    fallbackGroup.add(bridge);

    // Side structural stiffening ribs
    const ribGeom = this.trackGeom(new THREE.BoxGeometry(0.005, 0.044, 0.018));
    for (const sx of [-0.018, 0.018]) {
      const rib = new THREE.Mesh(ribGeom, this.materials.so101BlackPLA);
      rib.position.set(sx, 0, -0.016);
      rib.castShadow = true;
      fallbackGroup.add(rib);
    }
    this.group.add(fallbackGroup);

    // Load official Pollen Robotics `SO-ARM_Interface.stl` (authored in mm -> scale 0.001)
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.soArmInterface,
      parent: this.group,
      material: this.materials.so101BlackPLA,
      position: [0, 0, -0.007],
      scale: 0.001,
      center: true,
      onLoaded: () => {
        this.cadMeshCount++;
      },
    });
  }

  private buildHornBolts(): void {
    // 4x stainless steel M2.5 socket-head bolts in classic 16mm square pattern around horn
    const boltHeadGeom = this.trackGeom(new THREE.CylinderGeometry(0.0024, 0.0024, 0.0024, 12));
    boltHeadGeom.rotateX(Math.PI / 2);
    const washerGeom = this.trackGeom(new THREE.CylinderGeometry(0.0033, 0.0033, 0.0008, 12));
    washerGeom.rotateX(Math.PI / 2);

    const boltOffsets: Array<[number, number]> = [
      [0.0085, 0.0085],
      [-0.0085, 0.0085],
      [0.0085, -0.0085],
      [-0.0085, -0.0085],
    ];
    for (const [bx, by] of boltOffsets) {
      const bolt = new THREE.Mesh(boltHeadGeom, this.materials.stainlessBolt);
      bolt.position.set(bx, by, -0.0085);
      this.group.add(bolt);

      const washer = new THREE.Mesh(washerGeom, this.materials.stainlessBolt);
      washer.position.set(bx, by, -0.0074);
      this.group.add(washer);
    }

    // 2x lateral M2.5 retention screws into the Amazing Hand wrist collar
    const sideBoltGeom = this.trackGeom(new THREE.CylinderGeometry(0.0021, 0.0021, 0.003, 10));
    sideBoltGeom.rotateZ(Math.PI / 2);
    for (const sy of [-0.027, 0.027]) {
      const sb = new THREE.Mesh(sideBoltGeom, this.materials.stainlessBolt);
      sb.position.set(0, sy, -0.022);
      this.group.add(sb);
    }
  }

  private buildCableHarness(): void {
    // Side cable pass-through grommet & rubber strain-relief boot on the dark wrist collar
    const grommetGeom = this.trackGeom(new THREE.TorusGeometry(0.0046, 0.0016, 8, 16));
    grommetGeom.rotateY(Math.PI / 2);
    const grommet = new THREE.Mesh(grommetGeom, this.materials.servoHousingDark);
    grommet.position.set(-0.021, -0.015, -0.0215);
    this.group.add(grommet);

    const bootGeom = this.trackGeom(new THREE.CylinderGeometry(0.0032, 0.0042, 0.006, 10));
    bootGeom.rotateZ(Math.PI / 2);
    const boot = new THREE.Mesh(bootGeom, this.materials.servoHousingDark);
    boot.position.set(-0.0225, -0.015, -0.0215);
    this.group.add(boot);

    // 3-wire red/white/black ribbon loop bridging SO-101 wrist to Amazing Hand palm bus
    // Terminates cleanly inside the black adapter collar seam (z = -0.022, well before teal shell at z = -0.026)
    const wireSpecs: Array<{ offset: number; mat: THREE.Material }> = [
      { offset: -0.0016, mat: this.materials.wireRed },
      { offset: 0.0, mat: this.materials.wireWhite },
      { offset: 0.0016, mat: this.materials.wireBlack },
    ];

    for (const ws of wireSpecs) {
      const curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(-0.019, -0.013 + ws.offset, 0.016),
        new THREE.Vector3(-0.036, -0.018 + ws.offset, 0.003),
        new THREE.Vector3(-0.035, -0.019 + ws.offset, -0.013),
        new THREE.Vector3(-0.022, -0.015 + ws.offset, -0.0215),
      ]);
      const tubeGeom = this.trackGeom(new THREE.TubeGeometry(curve, 16, 0.00085, 6, false));
      const wire = new THREE.Mesh(tubeGeom, ws.mat);
      wire.castShadow = true;
      this.group.add(wire);
    }
  }

  private buildWristCameraAndLed(): {
    camMount: THREE.Object3D;
    spotLight: THREE.SpotLight;
    spotTarget: THREE.Object3D;
    ledRing: THREE.Mesh;
  } {
    // Dorsal camera mount arm perched on +X side of wrist_roll (top of wrist when arm reaches out)
    const bracketGroup = new THREE.Group();
    bracketGroup.name = 'WristCameraBracket';
    this.group.add(bracketGroup);

    // Low-profile dorsal camera bridge hugging ~5mm above R-Top_Shell (peaks at +X = 0.0416m
    // out to Z = -0.1356m) so the camera rides compactly (~9.0 cm above eePos, down from 12.8 cm)
    // without snagging overhanging leaves, while giving the 64 deg Wrist Cam a crystal-clear view
    // of target berries AND both open/closed harvest_cup fingers along the bottom frame edge!
    const riserCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.018, 0.0, -0.014),
      new THREE.Vector3(0.046, 0.0, -0.028),
      new THREE.Vector3(0.051, 0.0, -0.076),
      new THREE.Vector3(0.051, 0.0, -0.118),
    ]);
    const riserGeom = this.trackGeom(new THREE.TubeGeometry(riserCurve, 18, 0.0040, 10, false));
    const riser = new THREE.Mesh(riserGeom, this.materials.so101BlackPLA);
    riser.castShadow = true;
    bracketGroup.add(riser);

    // Thin micro-coax camera ribbon neatly clipped along underside of the low-profile bridge
    const camWireCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.020, 0.004, -0.012),
      new THREE.Vector3(0.043, 0.004, -0.028),
      new THREE.Vector3(0.047, 0.004, -0.074),
      new THREE.Vector3(0.047, 0.003, -0.115),
    ]);
    const camWireGeom = this.trackGeom(new THREE.TubeGeometry(camWireCurve, 14, 0.0010, 6, false));
    const camWire = new THREE.Mesh(camWireGeom, this.materials.wireBlack);
    bracketGroup.add(camWire);

    // Camera optical frame mount:
    // In Three.js PerspectiveCamera convention, camera looks down local `-Z`, `+Y` is UP.
    // Rotating `-PI/2` around Z aligns camera `+Y` with wrist_roll `+X` (dorsal/up),
    // and pitching `-0.410 rad` (-23.5 deg downward) from (0.051, 0.0, -0.124) places the lens
    // right at the knuckle crest (~9.0 cm above eePos, 0% dorsal shell blocking) while framing
    // closed harvest_cup fingers & leading fingertips along the bottom margin and berries dead-center!
    const camMount = new THREE.Group();
    camMount.name = 'WristCameraHousing';
    camMount.position.set(0.051, 0.0, -0.124);
    camMount.rotation.set(0, 0, -Math.PI / 2);
    camMount.rotateX(-0.410);
    this.group.add(camMount);

    // Dedicated optical anchor just in front of lens glass & LED bezel (prevents near-plane self-occlusion)
    const opticalLensAnchor = new THREE.Object3D();
    opticalLensAnchor.name = 'WristCameraOpticalFrame';
    opticalLensAnchor.position.set(0, 0, -0.016);
    camMount.add(opticalLensAnchor);

    // Sleek compact low-profile dark-anodized machine-vision camera pod
    const yokeGeom = this.trackGeom(new THREE.CylinderGeometry(0.0056, 0.0052, 0.006, 14));
    const yoke = new THREE.Mesh(yokeGeom, this.materials.so101BlackPLA);
    yoke.position.set(0, -0.008, 0.005);
    yoke.castShadow = true;
    camMount.add(yoke);

    // Main anodized aluminum camera chassis (compact 24 x 15 x 17 mm profile)
    const chassisGeom = this.trackGeom(new THREE.BoxGeometry(0.024, 0.015, 0.017));
    const chassis = new THREE.Mesh(chassisGeom, this.materials.cameraBarrel);
    chassis.position.set(0, 0, 0.003);
    chassis.castShadow = true;
    chassis.receiveShadow = true;
    camMount.add(chassis);

    // Machined cooling rib fins along rear sides of micro camera body
    const finGeom = this.trackGeom(new THREE.BoxGeometry(0.026, 0.012, 0.002));
    for (const fz of [0.001, 0.0052, 0.0094]) {
      const fin = new THREE.Mesh(finGeom, this.materials.servoHornMetal);
      fin.position.set(0, 0, fz);
      camMount.add(fin);
    }

    // Compact top lens sun-visor hood
    const visorGeom = this.trackGeom(new THREE.BoxGeometry(0.023, 0.0020, 0.010));
    const visor = new THREE.Mesh(visorGeom, this.materials.so101BlackPLA);
    visor.position.set(0, 0.0078, -0.0065);
    visor.castShadow = true;
    camMount.add(visor);

    // 4 tiny stainless M1.6 faceplate screws on front corners
    const faceScrewGeom = this.trackGeom(new THREE.CylinderGeometry(0.0009, 0.0009, 0.0014, 8));
    faceScrewGeom.rotateX(Math.PI / 2);
    for (const sx of [-0.0094, 0.0094]) {
      for (const sy of [-0.0054, 0.0054]) {
        const fs = new THREE.Mesh(faceScrewGeom, this.materials.stainlessBolt);
        fs.position.set(sx, sy, -0.0056);
        camMount.add(fs);
      }
    }

    // Stepped dark-anodized precision optical lens barrel + knurled focus ring
    const outerBarrelGeom = this.trackGeom(new THREE.CylinderGeometry(0.0072, 0.0078, 0.007, 24));
    outerBarrelGeom.rotateX(Math.PI / 2);
    const outerBarrel = new THREE.Mesh(outerBarrelGeom, this.materials.cameraBarrel);
    outerBarrel.position.set(0, 0, -0.0080);
    outerBarrel.castShadow = true;
    camMount.add(outerBarrel);

    const innerBarrelGeom = this.trackGeom(new THREE.CylinderGeometry(0.0055, 0.0062, 0.0038, 24));
    innerBarrelGeom.rotateX(Math.PI / 2);
    const innerBarrel = new THREE.Mesh(innerBarrelGeom, this.materials.servoHornMetal);
    innerBarrel.position.set(0, 0, -0.0110);
    camMount.add(innerBarrel);

    // Recessed multi-coated anti-reflective convex optical glass element
    const glassGeom = this.trackGeom(
      new THREE.SphereGeometry(0.0049, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.38),
    );
    glassGeom.rotateX(-Math.PI / 2);
    const glass = new THREE.Mesh(glassGeom, this.materials.cameraLensGlass);
    glass.position.set(0, 0, -0.0108);
    camMount.add(glass);

    // Subtle recessed smoked-diffuser LED bezel tucked cleanly around barrel rim
    const ledRingGeom = this.trackGeom(new THREE.TorusGeometry(0.0068, 0.00085, 10, 24));
    const ledRing = new THREE.Mesh(ledRingGeom, this.materials.wristLedEmissive);
    ledRing.position.set(0, 0, -0.0112);
    camMount.add(ledRing);

    // Balanced warm-white near-field Dusk LED SpotLight (intensity: 0.72, distance: 1.35, decay: 1.85)
    // Leaves 15–25 cm away stay crisply lit at EV 0.0 without blowing out to solid white!
    const spotTarget = new THREE.Object3D();
    spotTarget.position.set(0, -0.012, -0.45);
    camMount.add(spotTarget);

    const spotLight = new THREE.SpotLight(0xfff1d6, 0.0, 1.35, Math.PI / 3.0, 0.86, 1.85);
    spotLight.position.set(0, 0.003, -0.006);
    spotLight.target = spotTarget;
    spotLight.castShadow = false; // Avoid shadow map overhead for work-light fill
    camMount.add(spotLight);

    return { camMount: opticalLensAnchor, spotLight, spotTarget, ledRing };
  }

  public getHandMountGroup(): THREE.Group {
    return this.handMountGroup;
  }

  public getWristCameraWorldPose(out?: WorldPose): WorldPose {
    this.wristCameraMount.updateWorldMatrix(true, false);
    const position = out ? out.position : new THREE.Vector3();
    const quaternion = out ? out.quaternion : new THREE.Quaternion();
    this.wristCameraMount.getWorldPosition(position);
    this.wristCameraMount.getWorldQuaternion(quaternion);
    return { position, quaternion };
  }

  /**
   * World-space orthonormal optical basis of the Wrist Camera lens (`origin`, `forward`, `right`, `up`),
   * matching Three.js PerspectiveCamera axes (`-Z` forward into scene, `+X` image right, `+Y` image up).
   */
  public getWristOpticalBasis(): OpticalBasis {
    const { position, quaternion } = this.getWristCameraWorldPose();
    return {
      origin: position,
      forward: new THREE.Vector3(0, 0, -1).applyQuaternion(quaternion).normalize(),
      right: new THREE.Vector3(1, 0, 0).applyQuaternion(quaternion).normalize(),
      up: new THREE.Vector3(0, 1, 0).applyQuaternion(quaternion).normalize(),
    };
  }

  public setLedOn(on: boolean): void {
    this.ledOn = on;
    this.spotLight.intensity = on ? 0.72 : 0.0;
    this.materials.wristLedEmissive.emissiveIntensity = on ? 1.55 : 0.0;
  }

  public isLedOn(): boolean {
    return this.ledOn;
  }

  public hasCadLoaded(): boolean {
    return this.cadMeshCount > 0;
  }

  public dispose(): void {
    for (const g of this.geometries) g.dispose();
    this.geometries.length = 0;
    this.spotLight.dispose();
    void this.ledRingMesh;
    void this.spotTarget;
  }
}
