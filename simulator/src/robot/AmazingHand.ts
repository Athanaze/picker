import * as THREE from 'three';
import type RAPIER from '@dimforge/rapier3d-compat';
import {
  DefaultCollisionMasks,
  FINGER_NAMES,
  type AmazingHandState,
  type DebugContactPoint,
  type FingerName,
  type FingerState,
  type GraspPreset,
  type HandFingerTargets,
  type IPhysicsWorld,
  type SolidCollisionPrimitive,
} from '../types/sim';
import { attachStlWithFallback, CAD_PATHS } from './cadLoader';
import {
  createRigidContactHit,
  evalRobotPoolVsRigidObstacles,
  RigidColliderPool,
  RigidPairGuard,
  type RigidContactHit,
} from './RigidCollision';
import type { RobotMaterialLibrary } from './RobotTextures';

/**
 * Pollen Robotics Amazing Hand (8-DOF, 4-Finger Dexterous Humanoid Hand).
 *
 * Authentic geometry & kinematics from official `pollen-robotics/AmazingHand`
 * Right Hand MJCF (`Demo/AHSimulation/AHSimulation/AH_Right/mjcf/robot.xml`)
 * + `cad/stl/Amazing Hand Parts - R-Palm_Shell.stl` & `R-Top_Shell.stl`.
 *
 * Features:
 * - Two-material build: rigid matte dark-grey/black 3D-printed inner skeleton
 *   ("bones" + palm chassis + 8 Feetech SCS0009 micro-servos + pushrods) +
 *   compliant soft grippy matte-teal TPU outer shells & charcoal ribbed tip pads!
 * - Differential parallel actuation (2 micro-servos per finger driving coupled
 *   MCP+PIP flexion and lateral abduction/adduction)
 * - Individual finger control + all 6 grasp presets (`open`, `spread`, `pinch`,
 *   `tripod`, `harvest_cup`, `curl`)
 * - Kinematic Rapier3D bodies + high-friction colliders on palm and every finger
 *   phalanx with real contact force feedback & compliant berry-safe yielding!
 */

interface FingerMountSpec {
  name: FingerName;
  knucklePos: [number, number, number];
  /** MuJoCo quaternion [w, x, y, z] of knuckle site `closing_1 (i)_2` */
  knuckleQuatWxyz: [number, number, number, number];
  /** Two Feetech SCS0009 servo horn positions in palm frame */
  servoHornPos: [[number, number, number], [number, number, number]];
  mcpRestRad: number;
  pipRestRad: number;
  maxMcpFlexRad: number;
  maxPipFlexRad: number;
  maxAbductRad: number;
}

const FINGER_MOUNT_SPECS: readonly FingerMountSpec[] = [
  {
    name: 'index',
    knucklePos: [-0.015, 0.0245, 0.1022],
    knuckleQuatWxyz: [0.5, 0.5, -0.5, -0.5],
    servoHornPos: [
      [-0.00755, 0.03055, 0.0698],
      [-0.00755, 0.01845, 0.0698],
    ],
    mcpRestRad: 0.06,
    pipRestRad: 0.08,
    maxMcpFlexRad: 1.08,
    maxPipFlexRad: 1.04,
    maxAbductRad: 0.34,
  },
  {
    name: 'middle',
    knucklePos: [-0.015, -0.0083, 0.0961543],
    knuckleQuatWxyz: [0.473147, 0.525483, -0.473147, -0.525483],
    servoHornPos: [
      [-0.00755, 0.00110358, 0.0645642],
      [-0.00755, -0.0109301, 0.0632994],
    ],
    mcpRestRad: 0.06,
    pipRestRad: 0.08,
    maxMcpFlexRad: 1.08,
    maxPipFlexRad: 1.04,
    maxAbductRad: 0.34,
  },
  {
    name: 'ring',
    knucklePos: [-0.015, -0.0405, 0.0851417],
    knuckleQuatWxyz: [0.437766, 0.555303, -0.437766, -0.555303],
    servoHornPos: [
      [-0.00755, -0.0270535, 0.0550493],
      [-0.00755, -0.0388192, 0.0522246],
    ],
    mcpRestRad: 0.06,
    pipRestRad: 0.08,
    maxMcpFlexRad: 1.08,
    maxPipFlexRad: 1.04,
    maxAbductRad: 0.34,
  },
  {
    name: 'thumb',
    knucklePos: [0.0280778, 0.0245, 0.0262],
    knuckleQuatWxyz: [0.0, 0.573576, 0.819152, 0.0],
    servoHornPos: [
      [-0.000298971, 0.00773341, 0.03365],
      [-0.00443741, 0.0191037, 0.03365],
    ],
    // Natural anatomical resting thumb opposition curve (avoids stiff 90° downward stick!)
    mcpRestRad: 0.24,
    pipRestRad: 0.20,
    maxMcpFlexRad: 0.84,
    maxPipFlexRad: 0.76,
    maxAbductRad: 0.62,
  },
] as const;

/** Exact center of opposing fingertip rubber-pad pocket in AmazingHand frame (matches GRASP_CENTER_IN_WRIST_ROLL: err=0.6–2.1mm, dot=-0.97..-1.00 across 17–20mm berries & +5mm pedicel lift!) */
const GRASP_POCKET_IN_HAND = new THREE.Vector3(0.066, 0.022, 0.113);

/**
 * Finger contact telemetry. A finger reports contact when the physical contact force on it (berry soft-body
 * reaction, a pressed cane, a rigid obstacle stop, a loose berry body) is at least FINGER_CONTACT_FORCE_N.
 * Cane segments are Rapier capsules inflated by CANE_RAPIER_INFLATION_M over the real cane radius
 * (CanePhysics: nodeRadius + 0.005 m) and the plant's cane solver holds cane nodes CANE_SOLVER_SKIN_M off robot
 * parts, so a fingertip touching a cane overlaps that capsule by ~3.5 mm with no real overlap at all. The raw
 * Rapier penalty (450 N/m x overlap) read that as 1.5-7 N (a "contact" 5 mm before the finger met the cane, which
 * then saturated servo loads); a cane reacts with its bending stiffness instead (node springs 11-25 N/m), so its
 * contact force is CANE_TOUCH_N while within the solver skin plus CANE_CONTACT_STIFFNESS_N_PER_M x the real overlap
 * beyond it.
 */
const FINGER_CONTACT_FORCE_N = 0.08;
const CANE_RAPIER_INFLATION_M = 0.005;
const CANE_SOLVER_SKIN_M = 0.0015;
const CANE_TOUCH_N = 0.04;
const CANE_CONTACT_STIFFNESS_N_PER_M = 25;
/** Opposing thumb-vs-finger squeeze (N) on one berry above which the hand counts as holding it */
const PINCH_HOLD_MIN_SQUEEZE_N = 0.1;

/** Exact 1:1 distal TPU shell + rubber pad capsule radius (meters) matching `distal_shell.stl` (±10.8 mm) & `tipPad` */
const DISTAL_PAD_RADIUS_M = 0.0108;
/** Minimum center-to-center distance between thumb & opposing finger distal pads (~1 mm soft rubber kiss, zero self-clip) */
const MIN_OPPOSING_PAD_CENTER_DIST_M = DISTAL_PAD_RADIUS_M * 2.0 - 0.0010;
/** Rigid-contact non-penetration tolerance for individual closing fingers (strictly < 1 mm) */
const RIGID_FINGER_CONTACT_TOL_M = 0.0005;
/** Non-deepening tolerance (0.1 µm) shared with the arm sweep: lets in-contact fingers open/slide out, never push in */
const RIGID_MONOTONIC_EPS_M = 1e-7;
/** Max swept distance of any finger capsule core point per rigid sub-step (6 mm << 2 × 10.8 mm pad) */
const FINGER_SWEEP_STEP_M = 0.006;
/**
 * Sub-step cap per finger sweep: worst case one 50 ms frame closes 0.52 flex (×0.123 m) while swinging 1.03
 * abduction (×0.06 m) = 0.125 m -> 21 sub-steps, so 24 keeps every check <= 6 mm.
 */
const FINGER_MAX_SWEEP_SUBSTEPS = 24;
/** Measured max capsule-core travel per unit flex (m): 0.1217 fingers / 0.0927 thumb (MCP + PIP coupled) */
const FINGER_FLEX_LEVER_M = 0.123;
const THUMB_FLEX_LEVER_M = 0.094;
/** Measured max capsule-core travel per unit abduction (m): 0.028 fingers / 0.0484 thumb (0.62 rad thumb swing) */
const FINGER_ABDUCT_LEVER_M = 0.04;
const THUMB_ABDUCT_LEVER_M = 0.06;
/** Module-level constant avoiding per-frame array allocation in resolveFingerSelfCollision */
const OPPOSING_FINGER_NAMES: readonly FingerName[] = ['index', 'middle', 'ring'] as const;

interface PresetFingerDef {
  flex: number;
  abduct: number;
}

const GRASP_PRESETS: Record<
  GraspPreset,
  { compliance: number; fingers: Record<FingerName, PresetFingerDef> }
> = {
  // Relaxed humanoid pre-grasp cascade (wide opening, 0 pads touching pocket, closure=0.169 << 0.24 for instant drop!)
  open: {
    compliance: 0.72,
    fingers: {
      index: { flex: 0.14, abduct: 0.10 },
      middle: { flex: 0.16, abduct: 0.0 },
      ring: { flex: 0.19, abduct: -0.10 },
      thumb: { flex: 0.20, abduct: 0.45 },
    },
  },
  spread: {
    compliance: 0.55,
    fingers: {
      index: { flex: 0.02, abduct: 0.85 },
      middle: { flex: 0.02, abduct: 0.0 },
      ring: { flex: 0.03, abduct: -0.85 },
      thumb: { flex: 0.05, abduct: -0.35 },
    },
  },
  // Precision 2-finger opposing index + thumb pinch right onto GRASP_POCKET_IN_HAND (closes on 17–20 mm berries; surface-stop catches at 1.5–2.0 mm!)
  pinch: {
    compliance: 0.74,
    fingers: {
      index: { flex: 0.90, abduct: -0.10 },
      middle: { flex: 0.28, abduct: -0.10 },
      ring: { flex: 0.26, abduct: -0.14 },
      thumb: { flex: 0.85, abduct: 0.68 },
    },
  },
  // Symmetrical 3-point tripod opposing index, middle & thumb around a 17–20 mm berry
  tripod: {
    compliance: 0.78,
    fingers: {
      index: { flex: 0.89, abduct: -0.20 },
      middle: { flex: 0.90, abduct: 0.35 },
      ring: { flex: 0.30, abduct: -0.14 },
      thumb: { flex: 0.85, abduct: 0.76 },
    },
  },
  // Gentle 4-finger compliant raspberry cradle: closes cleanly onto 17 mm unripe & 20 mm ripe berries; hard surface-stop catches at ~1.7 mm soft dimple!
  harvest_cup: {
    compliance: 0.84,
    fingers: {
      index: { flex: 0.90, abduct: -0.14 },
      middle: { flex: 0.90, abduct: 0.32 },
      ring: { flex: 0.86, abduct: 0.24 },
      thumb: { flex: 0.86, abduct: 0.74 },
    },
  },
  // Full crush fist: opposing pads drive deeply into GRASP_POCKET_IN_HAND (caught at <=4.2–4.5 mm by surface-stop, zero pass-through!)
  curl: {
    compliance: 0.45,
    fingers: {
      index: { flex: 0.96, abduct: -0.10 },
      middle: { flex: 0.96, abduct: 0.22 },
      ring: { flex: 0.96, abduct: 0.16 },
      thumb: { flex: 0.92, abduct: 0.74 },
    },
  },
};

interface FingerRig {
  spec: FingerMountSpec;
  fingerIndex: 0 | 1 | 2 | 3;
  /** Precomputed collider IDs (avoids per-probe template-string allocations in rigid sweeps) */
  proxId: string;
  distId: string;
  knuckleFrame: THREE.Group;
  abductPivot: THREE.Group;
  mcpPivot: THREE.Group;
  pipPivot: THREE.Group;
  tipMarker: THREE.Object3D;
  tipPadMat: THREE.MeshPhysicalMaterial;
  proxColliderAnchor: THREE.Object3D;
  distColliderAnchor: THREE.Object3D;
  proxCapA: THREE.Object3D;
  proxCapB: THREE.Object3D;
  distCapA: THREE.Object3D;
  distCapB: THREE.Object3D;
  hornMeshes: [THREE.Group, THREE.Group];
  pushrodMeshes: [THREE.Mesh, THREE.Mesh];
  flex: number;
  abduct: number;
  targetFlex: number;
  targetAbduct: number;
  compliance: number;
  compliantYieldOffset: number;
  contactStopOffset: number;
  contactForceN: number;
  externalBerryForceN: number;
  externalContactDepthM: number;
  juiceStain: number;
  servoLoads: [number, number];
  proxBody?: RAPIER.RigidBody;
  proxCollider?: RAPIER.Collider;
  distBody?: RAPIER.RigidBody;
  distCollider?: RAPIER.Collider;
}

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

/** Exact squared minimum distance between two 3D line segments (p1..q1) and (p2..q2) — zero heap allocations */
function segmentSegmentDistSq(
  p1: THREE.Vector3,
  q1: THREE.Vector3,
  p2: THREE.Vector3,
  q2: THREE.Vector3,
): number {
  const d1x = q1.x - p1.x;
  const d1y = q1.y - p1.y;
  const d1z = q1.z - p1.z;
  const d2x = q2.x - p2.x;
  const d2y = q2.y - p2.y;
  const d2z = q2.z - p2.z;
  const rx = p1.x - p2.x;
  const ry = p1.y - p2.y;
  const rz = p1.z - p2.z;

  const a = d1x * d1x + d1y * d1y + d1z * d1z;
  const e = d2x * d2x + d2y * d2y + d2z * d2z;
  const f = d2x * rx + d2y * ry + d2z * rz;

  let s = 0;
  let t = 0;

  if (a <= 1e-10 && e <= 1e-10) {
    return rx * rx + ry * ry + rz * rz;
  }
  if (a <= 1e-10) {
    t = clamp(f / e, 0, 1);
  } else {
    const c = d1x * rx + d1y * ry + d1z * rz;
    if (e <= 1e-10) {
      s = clamp(-c / a, 0, 1);
    } else {
      const b = d1x * d2x + d1y * d2y + d1z * d2z;
      const denom = a * e - b * b;
      s = denom > 1e-10 ? clamp((b * f - c * e) / denom, 0, 1) : 0;
      t = (b * s + f) / e;
      if (t < 0) {
        t = 0;
        s = clamp(-c / a, 0, 1);
      } else if (t > 1) {
        t = 1;
        s = clamp((b - c) / a, 0, 1);
      }
    }
  }

  const dx = rx + d1x * s - d2x * t;
  const dy = ry + d1y * s - d2y * t;
  const dz = rz + d1z * s - d2z * t;
  return dx * dx + dy * dy + dz * dz;
}

export class AmazingHand {
  public readonly group: THREE.Group;
  private readonly materials: RobotMaterialLibrary;
  private readonly tpuVertexColorMat: THREE.MeshPhysicalMaterial;
  private readonly physics?: IPhysicsWorld;
  private readonly fingerRigs: Record<FingerName, FingerRig>;
  private readonly geometries: THREE.BufferGeometry[] = [];
  private palmAnchor: THREE.Object3D;
  private palmHullCenter: THREE.Object3D;
  private palmBaseCenter: THREE.Object3D;
  private knuckleRidgeA: THREE.Object3D;
  private knuckleRidgeB: THREE.Object3D;
  private palmBody?: RAPIER.RigidBody;
  private palmCollider?: RAPIER.Collider;

  private preset: GraspPreset | 'custom' = 'open';
  private globalCompliance = 0.72;
  private heldBerryId: string | null = null;
  private totalContactForceN = 0;
  private gripSqueezeForceN = 0;
  private hasExternalBerryFeedback = false;
  /** Opposing berry pinch from the last plant feedback (thumb + >= 1 opposing finger on the SAME berry) */
  private externalPinched = false;
  private readonly _pinchThumbN = new Map<string, number>();
  private readonly _pinchOppN = new Map<string, [number, number, number]>();
  private cadLoadedCount = 0;

  private readonly _tmpPos = new THREE.Vector3();
  private readonly _tmpPosB = new THREE.Vector3();
  private readonly _tmpPosC = new THREE.Vector3();
  private readonly _tmpPosD = new THREE.Vector3();
  private readonly _tmpQuat = new THREE.Quaternion();
  private readonly _tmpV1 = new THREE.Vector3();
  private readonly _tmpV2 = new THREE.Vector3();
  private readonly _tmpV3 = new THREE.Vector3();
  private readonly _graspCenter = new THREE.Vector3();
  private readonly _upVec = new THREE.Vector3(0, 1, 0);
  private readonly _basePadColor = new THREE.Color(0xffffff);
  private readonly _stainPadColor = new THREE.Color(0x6e1026);
  /** Pre-allocated 2-capsule pool & hit struct for zero-allocation per-finger rigid contact bisection */
  private readonly _fingerRigidPool = new RigidColliderPool(2);
  private readonly _fingerRigidHit: RigidContactHit = createRigidContactHit();
  private readonly _lastFingerRigidHit: RigidContactHit = createRigidContactHit();
  /** Per-(finger capsule, obstacle) non-deepening rule (2 capsule rows × obstacle columns, zero allocation) */
  private readonly _fingerGuard = new RigidPairGuard(
    RIGID_FINGER_CONTACT_TOL_M,
    RIGID_MONOTONIC_EPS_M,
    RIGID_FINGER_CONTACT_TOL_M,
    RIGID_FINGER_CONTACT_TOL_M,
    2,
    96,
  );
  /** Last update(): rigid-stop contact flag + lever-weighted finger progress / proposed travel (m) for stall confirmation */
  private readonly _fingerRigidMotion = { contact: false, progressM: 0, proposedM: 0 };
  /** Per-finger flex / abduction at the start of update() (FINGER_NAMES order) for the net-progress measure */
  private readonly _fingerStartFlex = new Float64Array(4);
  private readonly _fingerStartAbduct = new Float64Array(4);
  /**
   * Per-finger best (smallest) lever-weighted distance to the commanded target reached since that target was set,
   * plus the target it refers to (NaN = re-arm). Progress is only credited when a digit beats its best, so a
   * digit the opposing-pad clamp bounces in/out (across or within frames, at any FPS) never looks "busy".
   */
  private readonly _fingerBestErrM = new Float64Array(4);
  private readonly _fingerBestTgtFlex = new Float64Array(4).fill(Number.NaN);
  private readonly _fingerBestTgtAbduct = new Float64Array(4).fill(Number.NaN);

  constructor(materials: RobotMaterialLibrary, physics?: IPhysicsWorld) {
    this.materials = materials;
    this.tpuVertexColorMat = materials.ahSoftTpuShell.clone();
    this.tpuVertexColorMat.vertexColors = true;
    this.physics = physics;

    this.group = new THREE.Group();
    this.group.name = 'Pollen_AmazingHand_Right';

    this.palmAnchor = new THREE.Object3D();
    this.palmAnchor.position.set(0.002, -0.008, 0.056);
    this.group.add(this.palmAnchor);

    // CAD-verified full-hull palm anchors enclosing >99.5% of R-Palm_Shell + R-Top_Shell + r_hand_plate + knuckle ridge
    // while keeping >22 mm clear gap in front of upper palm for berries seated in GRASP_POCKET_IN_HAND!
    this.palmHullCenter = new THREE.Object3D();
    this.palmHullCenter.position.set(-0.010, -0.006, 0.057);
    this.palmBaseCenter = new THREE.Object3D();
    this.palmBaseCenter.position.set(0.003, -0.004, 0.026);
    this.knuckleRidgeA = new THREE.Object3D();
    this.knuckleRidgeA.position.set(-0.022, 0.038, 0.102);
    this.knuckleRidgeB = new THREE.Object3D();
    this.knuckleRidgeB.position.set(-0.022, -0.048, 0.088);
    this.group.add(this.palmHullCenter, this.palmBaseCenter, this.knuckleRidgeA, this.knuckleRidgeB);

    // 1. Build palm chassis (inner rigid skeleton, 8 SCS0009 micro-servos, soft TPU outer shell)
    this.buildPalmAssembly();

    // 2. Build all 4 articulated fingers (Index, Middle, Ring, opposable Thumb)
    const rigs = {} as Record<FingerName, FingerRig>;
    for (let i = 0; i < FINGER_MOUNT_SPECS.length; i++) {
      const spec = FINGER_MOUNT_SPECS[i];
      rigs[spec.name] = this.buildFinger(spec, i as 0 | 1 | 2 | 3);
    }
    this.fingerRigs = rigs;

    // 3. Apply initial relaxed open posture
    this.setPreset('open', 1.0, 0.75);
    for (const name of FINGER_NAMES) {
      const r = this.fingerRigs[name];
      r.flex = r.targetFlex;
      r.abduct = r.targetAbduct;
      this.applyFingerKinematics(r);
    }

    // 4. Register kinematic Rapier3D colliders for palm & all 8 finger phalanges
    this.initPhysicsColliders();
  }

  private trackGeom<T extends THREE.BufferGeometry>(g: T): T {
    this.geometries.push(g);
    return g;
  }

  private buildPalmAssembly(): void {
    // Procedural fallback palm (replaced cleanly once real STLs load)
    const palmFallback = new THREE.Group();
    const coreGeom = this.trackGeom(new THREE.BoxGeometry(0.036, 0.082, 0.088));
    const core = new THREE.Mesh(coreGeom, this.materials.ahSkeletonDark);
    core.position.set(-0.008, -0.008, 0.058);
    core.castShadow = true;
    core.receiveShadow = true;
    palmFallback.add(core);

    const shellPadGeom = this.trackGeom(new THREE.BoxGeometry(0.014, 0.076, 0.074));
    const shellPad = new THREE.Mesh(shellPadGeom, this.materials.ahSoftTpuShell);
    shellPad.position.set(0.015, -0.006, 0.062);
    shellPad.castShadow = true;
    palmFallback.add(shellPad);
    this.group.add(palmFallback);

    // Official MJCF `r_hand_plate`, `r_wrist_interface`, and soft TPU `R-Palm_Shell` & `R-Top_Shell`
    // All share the exact coordinate placement pos=(-0.0115, 0.0245, 0.1022), quat(wxyz)=(0.5, 0.5, -0.5, -0.5)
    const palmPos: [number, number, number] = [-0.0115, 0.0245, 0.1022];
    const palmQuatWxyz: [number, number, number, number] = [0.5, 0.5, -0.5, -0.5];

    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.wristInterface,
      parent: this.group,
      material: this.materials.ahSkeletonDark,
      position: palmPos,
      quaternion: palmQuatWxyz,
      quatOrder: 'wxyz',
      onLoaded: () => {
        this.cadLoadedCount++;
      },
    });

    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.handPlate,
      parent: this.group,
      material: this.materials.ahSkeletonDark,
      fallback: palmFallback,
      position: palmPos,
      quaternion: palmQuatWxyz,
      quatOrder: 'wxyz',
      onLoaded: () => {
        this.cadLoadedCount++;
      },
    });

    // Soft compliant matte-teal TPU outer palm & dorsal shells (authored in mm -> scale 0.001!)
    // Bake subtle recessed knuckle-socket & wrist-seam AO vertex colors so shells look tactile & grounded
    const applyPalmShellAo = (mesh: THREE.Mesh): void => {
      const geom = mesh.geometry.clone();
      const pos = geom.attributes.position;
      if (pos) {
        const colors = new Float32Array(pos.count * 3);
        const vLocal = new THREE.Vector3();
        // Cavity centers in r_hand_plate STL frame (meters, matching palmPos/palmQuatWxyz inverse):
        // y near 0 = knuckle rim sockets, y near -0.095 = wrist collar seam, x near 0.04..0.07 & y near -0.07 = thumb socket
        for (let i = 0; i < pos.count; i++) {
          vLocal.fromBufferAttribute(pos, i);
          // Knuckle rim crevice darkening (near top y > -0.014)
          const knuckleProx = clamp((vLocal.y + 0.018) / 0.022, 0, 1);
          // Wrist seam darkening (near bottom y < -0.078)
          const wristProx = clamp((-0.078 - vLocal.y) / 0.020, 0, 1);
          // Thumb socket cavity darkening
          const thumbDist = Math.hypot(vLocal.x - 0.056, vLocal.y + 0.072, vLocal.z + 0.015);
          const thumbProx = clamp(1 - thumbDist / 0.028, 0, 1);
          // Inner palm hollow shading
          const hollowProx = vLocal.z < -0.012 ? clamp((-0.012 - vLocal.z) / 0.032, 0, 1) * 0.45 : 0;

          const ao = clamp(
            1.0 - knuckleProx * 0.24 - wristProx * 0.22 - thumbProx * 0.26 - hollowProx * 0.22,
            0.56,
            1.0,
          );
          colors[i * 3] = ao;
          colors[i * 3 + 1] = ao * 0.99;
          colors[i * 3 + 2] = ao * 1.01;
        }
        geom.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        this.geometries.push(geom);
        mesh.geometry = geom;
        mesh.material = this.tpuVertexColorMat;
      }
      this.cadLoadedCount++;
    };

    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.palmShell,
      parent: this.group,
      material: this.materials.ahSoftTpuShell,
      position: palmPos,
      quaternion: palmQuatWxyz,
      quatOrder: 'wxyz',
      scale: 0.001,
      onLoaded: applyPalmShellAo,
    });

    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.topShell,
      parent: this.group,
      material: this.materials.ahSoftTpuShell,
      position: palmPos,
      quaternion: palmQuatWxyz,
      quatOrder: 'wxyz',
      scale: 0.001,
      onLoaded: applyPalmShellAo,
    });

    // 8 Feetech SCS0009 micro-servos seated inside the palm chassis (exact MJCF poses!)
    const servoPoses: Array<{ pos: [number, number, number]; quat: [number, number, number, number] }> = [
      { pos: [-0.022075, 0.03055, 0.0698], quat: [0.707107, 0, 0, 0.707107] },
      { pos: [-0.022075, 0.01845, 0.0698], quat: [0.707107, 0, 0, 0.707107] },
      { pos: [-0.022075, 0.00110358, 0.0645642], quat: [0.706138, 0.0370071, -0.0370071, 0.706138] },
      { pos: [-0.022075, -0.0109301, 0.0632994], quat: [0.706138, 0.0370071, -0.0370071, 0.706138] },
      { pos: [-0.022075, -0.0270535, 0.0550493], quat: [0.702205, 0.0831115, -0.0831115, 0.702205] },
      { pos: [-0.022075, -0.0388192, 0.0522246], quat: [0.702205, 0.0831115, -0.0831115, 0.702205] },
      { pos: [-0.000298971, 0.00773341, 0.019125], quat: [0.579228, -0.579228, 0.40558, -0.40558] },
      { pos: [-0.00443741, 0.0191037, 0.019125], quat: [0.579228, -0.579228, 0.40558, -0.40558] },
    ];

    for (const sp of servoPoses) {
      void attachStlWithFallback({
        url: CAD_PATHS.amazingHand.scs0009,
        parent: this.group,
        material: this.materials.ahServoMicro,
        position: sp.pos,
        quaternion: sp.quat,
        quatOrder: 'wxyz',
        castShadow: false,
      });
    }

    // Finger knuckle frames (4 pairs of rigid dark-grey mounting brackets)
    for (const spec of FINGER_MOUNT_SPECS) {
      void attachStlWithFallback({
        url: CAD_PATHS.amazingHand.fingerFrame1,
        parent: this.group,
        material: this.materials.ahSkeletonDark,
        position: [spec.knucklePos[0] + 0.0035, spec.knucklePos[1], spec.knucklePos[2]],
        quaternion: spec.knuckleQuatWxyz,
        quatOrder: 'wxyz',
      });
    }
  }

  private buildFinger(spec: FingerMountSpec, fingerIndex: 0 | 1 | 2 | 3): FingerRig {
    // 1. Knuckle Frame anchored at exact MJCF `closing_1 (i)_2`
    const knuckleFrame = new THREE.Group();
    knuckleFrame.name = `finger_knuckle_${spec.name}`;
    knuckleFrame.position.set(spec.knucklePos[0], spec.knucklePos[1], spec.knucklePos[2]);
    knuckleFrame.quaternion
      .set(
        spec.knuckleQuatWxyz[1],
        spec.knuckleQuatWxyz[2],
        spec.knuckleQuatWxyz[3],
        spec.knuckleQuatWxyz[0],
      )
      .normalize();
    this.group.add(knuckleFrame);

    // 2. Abduction/Adduction Gimbal Pivot (rotates around local Z)
    const abductPivot = new THREE.Group();
    abductPivot.name = `finger_abduct_${spec.name}`;
    knuckleFrame.add(abductPivot);

    // Gimbal mesh at knuckle pivot
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.gimbal,
      parent: abductPivot,
      material: this.materials.ahSkeletonDark,
      position: [0, 0, -0.002],
      castShadow: false,
    });

    // 3. MCP Flexion Pivot (rotates around local X; negative angle curls toward palm `-Z` of knuckle)
    const mcpPivot = new THREE.Group();
    mcpPivot.name = `finger_mcp_${spec.name}`;
    mcpPivot.position.set(0, 0, -0.0035);
    abductPivot.add(mcpPivot);

    // Proximal phalanx procedural fallback
    const proxFallback = new THREE.Group();
    const proxBoneGeom = this.trackGeom(new THREE.CylinderGeometry(0.0068, 0.0076, 0.048, 12));
    const proxBone = new THREE.Mesh(proxBoneGeom, this.materials.ahSkeletonDark);
    proxBone.position.set(0, 0.026, 0.002);
    proxBone.castShadow = true;
    proxFallback.add(proxBone);

    const proxShellGeom = this.trackGeom(new THREE.CapsuleGeometry(0.0096, 0.032, 6, 12));
    const proxShellFb = new THREE.Mesh(proxShellGeom, this.materials.ahSoftTpuShell);
    proxShellFb.position.set(0, 0.028, 0.001);
    proxShellFb.castShadow = true;
    proxFallback.add(proxShellFb);
    mcpPivot.add(proxFallback);

    // Subtle joint-crease AO on proximal & distal soft TPU shells (knuckle base y~0.008, PIP y~0.052)
    const applyPhalanxAo = (mesh: THREE.Mesh, isDistal: boolean): void => {
      const geom = mesh.geometry.clone();
      const pos = geom.attributes.position;
      if (pos) {
        const colors = new Float32Array(pos.count * 3);
        for (let i = 0; i < pos.count; i++) {
          const py = pos.getY(i);
          const pz = pos.getZ(i);
          let crease = 0;
          if (!isDistal) {
            // Proximal shell spans y=[0.008..0.0515]
            crease = Math.max(
              clamp((0.017 - py) / 0.011, 0, 1),
              clamp((py - 0.043) / 0.010, 0, 1),
            );
          } else {
            // Distal shell spans y=[0.053..0.0934]
            crease = clamp((0.062 - py) / 0.010, 0, 1);
          }
          const palmarShade = pz < -0.002 ? 0.07 : 0;
          const ao = clamp(1.0 - crease * 0.24 - palmarShade, 0.68, 1.0);
          colors[i * 3] = ao;
          colors[i * 3 + 1] = ao * 0.99;
          colors[i * 3 + 2] = ao * 1.01;
        }
        geom.setAttribute('color', new THREE.BufferAttribute(colors, 3));
        this.geometries.push(geom);
        mesh.geometry = geom;
        mesh.material = this.tpuVertexColorMat;
      }
    };

    // Real official Amazing Hand Proximal rigid skeleton + compliant soft TPU shell!
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.proximal,
      parent: mcpPivot,
      material: this.materials.ahSkeletonDark,
      fallback: proxFallback,
      position: [0, 0, 0],
      onLoaded: () => {
        this.cadLoadedCount++;
      },
    });
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.proximalShell,
      parent: mcpPivot,
      material: this.materials.ahSoftTpuShell,
      position: [0, 0, 0],
      onLoaded: (m) => applyPhalanxAo(m, false),
    });

    // Metallic PIP joint dowel pin
    const pipPinGeom = this.trackGeom(new THREE.CylinderGeometry(0.0015, 0.0015, 0.017, 10));
    pipPinGeom.rotateZ(Math.PI / 2);
    const pipPin = new THREE.Mesh(pipPinGeom, this.materials.stainlessBolt);
    pipPin.position.set(0, 0.052, 0.002);
    mcpPivot.add(pipPin);

    // 4. PIP Distal Flexion Pivot (at exact 52 mm proximal length)
    const pipPivot = new THREE.Group();
    pipPivot.name = `finger_pip_${spec.name}`;
    pipPivot.position.set(0, 0.052, 0);
    mcpPivot.add(pipPivot);

    // Distal phalanx procedural fallback
    const distFallback = new THREE.Group();
    const distShellGeom = this.trackGeom(new THREE.CapsuleGeometry(0.0086, 0.024, 6, 12));
    const distShellFb = new THREE.Mesh(distShellGeom, this.materials.ahSoftTpuShell);
    distShellFb.position.set(0, 0.021, 0.001);
    distShellFb.castShadow = true;
    distFallback.add(distShellFb);
    pipPivot.add(distFallback);

    // Real official Amazing Hand Distal rigid skeleton + soft TPU shell (offset -0.052 to align PIP!)
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.distal,
      parent: pipPivot,
      material: this.materials.ahSkeletonDark,
      fallback: distFallback,
      position: [0, -0.052, 0],
      onLoaded: () => {
        this.cadLoadedCount++;
      },
    });
    void attachStlWithFallback({
      url: CAD_PATHS.amazingHand.distalShell,
      parent: pipPivot,
      material: this.materials.ahSoftTpuShell,
      position: [0, -0.052, 0],
      onLoaded: (m) => applyPhalanxAo(m, true),
    });

    // Per-finger cloned soft grippy dark-charcoal TPU fingertip pad (supports realistic crimson juice staining on berry rupture!)
    const tipPadMat = this.materials.ahFingertipPad.clone();
    const tipPadGeom = this.trackGeom(new THREE.SphereGeometry(0.0078, 14, 10));
    tipPadGeom.scale(0.95, 1.38, 0.58);
    const tipPad = new THREE.Mesh(tipPadGeom, tipPadMat);
    tipPad.position.set(0, 0.031, -0.0075);
    pipPivot.add(tipPad);

    // Exact fingertip contact marker seated right on visual dark rubber tipPad surface
    const tipMarker = new THREE.Object3D();
    tipMarker.position.set(0, 0.031, -0.0115);
    pipPivot.add(tipMarker);

    // Collider anchor nodes on proximal & distal phalanges — 1:1 CAD match with proximal_shell.stl & distal_shell.stl!
    const proxColliderAnchor = new THREE.Object3D();
    proxColliderAnchor.position.set(0, 0.0295, 0.0022);
    mcpPivot.add(proxColliderAnchor);

    const proxCapA = new THREE.Object3D();
    proxCapA.position.set(0, 0.018, 0.0022);
    const proxCapB = new THREE.Object3D();
    proxCapB.position.set(0, 0.041, 0.0022);
    mcpPivot.add(proxCapA, proxCapB);

    const distColliderAnchor = new THREE.Object3D();
    distColliderAnchor.position.set(0, 0.021, -0.0002);
    pipPivot.add(distColliderAnchor);

    const distCapA = new THREE.Object3D();
    distCapA.position.set(0, 0.011, 0.0005);
    const distCapB = new THREE.Object3D();
    distCapB.position.set(0, 0.031, -0.0010);
    pipPivot.add(distCapA, distCapB);

    // 5. Differential Parallel Linkage Visuals: 2 white servo horns + 2 metallic brass-tipped pushrods
    const hornArmGeom = this.trackGeom(new THREE.BoxGeometry(0.004, 0.011, 0.003));
    const ballGeom = this.trackGeom(new THREE.SphereGeometry(0.0022, 8, 8));
    const rodGeom = this.trackGeom(new THREE.CylinderGeometry(0.0011, 0.0011, 1.0, 6));

    const horns: THREE.Group[] = [];
    const rods: THREE.Mesh[] = [];
    for (let m = 0; m < 2; m++) {
      const hPos = spec.servoHornPos[m];
      const hornGroup = new THREE.Group();
      hornGroup.position.set(hPos[0], hPos[1], hPos[2]);
      const arm = new THREE.Mesh(hornArmGeom, this.materials.ahServoHornWhite);
      arm.position.set(0, 0.004, 0);
      hornGroup.add(arm);
      const ball = new THREE.Mesh(ballGeom, this.materials.brassAccent);
      ball.position.set(0, 0.0085, 0);
      hornGroup.add(ball);
      this.group.add(hornGroup);
      horns.push(hornGroup);

      const rod = new THREE.Mesh(rodGeom, this.materials.stainlessBolt);
      rod.castShadow = false;
      this.group.add(rod);
      rods.push(rod);
    }

    return {
      spec,
      fingerIndex,
      proxId: `hand_${spec.name}_proximal`,
      distId: `hand_${spec.name}_pad`,
      knuckleFrame,
      abductPivot,
      mcpPivot,
      pipPivot,
      tipMarker,
      tipPadMat,
      proxColliderAnchor,
      distColliderAnchor,
      proxCapA,
      proxCapB,
      distCapA,
      distCapB,
      hornMeshes: [horns[0], horns[1]],
      pushrodMeshes: [rods[0], rods[1]],
      flex: 0.14,
      abduct: 0.0,
      targetFlex: 0.14,
      targetAbduct: 0.0,
      compliance: 0.72,
      compliantYieldOffset: 0,
      contactStopOffset: 0,
      contactForceN: 0,
      externalBerryForceN: 0,
      externalContactDepthM: 0,
      juiceStain: 0,
      servoLoads: [0.05, 0.05],
    };
  }

  private initPhysicsColliders(): void {
    if (!this.physics || !this.physics.ready) return;
    const R = this.physics.rapier;
    const world = this.physics.world;

    // Palm kinematic rigid body & collider
    this.palmBody = world.createRigidBody(R.RigidBodyDesc.kinematicPositionBased());
    this.palmCollider = world.createCollider(
      R.ColliderDesc.cuboid(0.020, 0.042, 0.044)
        .setCollisionGroups(DefaultCollisionMasks.handFingers)
        .setFriction(1.2)
        .setRestitution(0.04),
      this.palmBody,
    );
    this.physics.registerColliderTag(this.palmCollider.handle, {
      kind: 'hand_finger',
      id: 'palm',
    });

    // 4 fingers × (proximal + distal soft high-friction fingertip capsules)
    for (const name of FINGER_NAMES) {
      const rig = this.fingerRigs[name];

      const proxBody = world.createRigidBody(R.RigidBodyDesc.kinematicPositionBased());
      const proxCol = world.createCollider(
        R.ColliderDesc.capsule(0.0115, 0.0128)
          .setCollisionGroups(DefaultCollisionMasks.handFingers)
          .setFriction(1.3)
          .setRestitution(0.03),
        proxBody,
      );
      this.physics.registerColliderTag(proxCol.handle, {
        kind: 'hand_finger',
        id: name,
        subId: 'proximal',
      });
      rig.proxBody = proxBody;
      rig.proxCollider = proxCol;

      const distBody = world.createRigidBody(R.RigidBodyDesc.kinematicPositionBased());
      const distCol = world.createCollider(
        R.ColliderDesc.capsule(0.010, DISTAL_PAD_RADIUS_M)
          .setCollisionGroups(DefaultCollisionMasks.handFingers)
          .setFriction(1.5) // High-friction soft compliant TPU fingertip pad!
          .setRestitution(0.02),
        distBody,
      );
      this.physics.registerColliderTag(distCol.handle, {
        kind: 'hand_finger',
        id: name,
        subId: 'distal',
      });
      rig.distBody = distBody;
      rig.distCollider = distCol;
    }
  }

  private applyFingerKinematics(rig: FingerRig, skipVisualLinkages = false): void {
    const { spec } = rig;
    // Abduction around knuckle Z
    rig.abductPivot.rotation.z = rig.abduct * spec.maxAbductRad;

    // Coupled 4-bar flexion around knuckle X (negative X curls palmar-inward)
    const mcpAngle = -(spec.mcpRestRad + rig.flex * spec.maxMcpFlexRad);
    const pipAngle = -(spec.pipRestRad + rig.flex * spec.maxPipFlexRad);
    rig.mcpPivot.rotation.x = mcpAngle;
    rig.pipPivot.rotation.x = pipAngle;
    if (skipVisualLinkages) return;

    // Differential parallel SCS0009 servo horn rotation:
    // s0 = flex + 0.55 * abduct, s1 = flex - 0.55 * abduct
    const s0Angle = (rig.flex - 0.5) * 1.45 + rig.abduct * 0.65;
    const s1Angle = (rig.flex - 0.5) * 1.45 - rig.abduct * 0.65;
    rig.hornMeshes[0].rotation.x = s0Angle;
    rig.hornMeshes[1].rotation.x = s1Angle;

    // Update metallic pushrod links spanning servo horn ball -> finger knuckle side lugs
    const kPos = spec.knucklePos;
    for (let m = 0; m < 2; m++) {
      const hPos = spec.servoHornPos[m];
      const ang = m === 0 ? s0Angle : s1Angle;
      // Start at rotating servo horn tip
      this._tmpV1.set(
        hPos[0] + 0.003,
        hPos[1] + Math.cos(ang) * 0.008,
        hPos[2] + Math.sin(ang) * 0.008,
      );
      // End at finger knuckle differential attachment lug
      const sideSign = m === 0 ? 1 : -1;
      this._tmpV2.set(
        kPos[0] + 0.007 + rig.flex * 0.008,
        kPos[1] + sideSign * 0.006,
        kPos[2] + 0.006 - rig.flex * 0.006,
      );
      const rod = rig.pushrodMeshes[m];
      rod.position.addVectors(this._tmpV1, this._tmpV2).multiplyScalar(0.5);
      const dir = this._tmpV2.sub(this._tmpV1);
      const len = Math.max(0.005, dir.length());
      rod.scale.set(1, len, 1);
      rod.quaternion.setFromUnitVectors(this._upVec, dir.normalize());
    }
  }

  public setFingers(targets: HandFingerTargets): void {
    this.preset = 'custom';
    if (targets.compliance !== undefined) {
      this.globalCompliance = clamp(targets.compliance, 0, 1);
    }
    for (const name of FINGER_NAMES) {
      const t = targets[name];
      const rig = this.fingerRigs[name];
      if (!t) continue;
      if (t.flex !== undefined) rig.targetFlex = clamp(t.flex, 0, 1);
      if (t.abduct !== undefined) rig.targetAbduct = clamp(t.abduct, -1, 1);
      if (t.compliance !== undefined) rig.compliance = clamp(t.compliance, 0, 1);
      else if (targets.compliance !== undefined) rig.compliance = this.globalCompliance;
    }
  }

  public setPreset(preset: GraspPreset, closure = 1.0, compliance?: number): void {
    const def = GRASP_PRESETS[preset];
    if (!def) return;
    this.preset = preset;
    const cRaw = clamp(closure, 0, 1.15);
    // Smooth ergonomic closure mapping: closure in [0.5..1.0] (e.g. 0.74 harvest_cup!) drives
    // opposing pads cleanly into full contact on a 20mm berry while compliance governs peak squeeze force!
    const effScale =
      cRaw >= 0.5 ? 0.86 + 0.14 * clamp((cRaw - 0.5) / 0.5, 0, 1.3) : cRaw * 1.72;
    const comp = clamp(compliance ?? def.compliance, 0, 1);
    this.globalCompliance = comp;

    for (const name of FINGER_NAMES) {
      const rig = this.fingerRigs[name];
      const fd = def.fingers[name];
      const scaledFlex =
        preset === 'open' || preset === 'spread'
          ? fd.flex
          : clamp(fd.flex * effScale, 0, 1);
      rig.targetFlex = scaledFlex;
      rig.targetAbduct = fd.abduct;
      rig.compliance = comp;
      if (preset === 'open' || preset === 'spread') {
        rig.compliantYieldOffset = 0;
        rig.contactStopOffset = 0;
      }
    }
  }

  public setHeldBerry(berryId: string | null): void {
    this.heldBerryId = berryId;
  }

  /**
   * Receives real per-finger viscoelastic berry contact reaction forces (N) & penetration depths (m)
   * from @plant-physics, driving hard non-penetration surface stops, compliant servo yielding, and
   * realistic crimson raspberry-juice staining on rupture.
   */
  public setExternalFingerContacts(
    forcesN: [number, number, number, number],
    stainRupture = false,
    fingerStains?: [boolean, boolean, boolean, boolean],
    contactDepthM?: [number, number, number, number],
    contacts?: ReadonlyArray<DebugContactPoint>,
  ): void {
    this.hasExternalBerryFeedback = true;
    this.updatePinchFromContacts(contacts);
    for (let i = 0; i < FINGER_NAMES.length; i++) {
      const rig = this.fingerRigs[FINGER_NAMES[i]];
      rig.externalBerryForceN = Math.max(0, forcesN[i] || 0);
      rig.externalContactDepthM = contactDepthM ? Math.max(0, contactDepthM[i] || 0) : 0;

      const shouldStain =
        stainRupture &&
        (fingerStains ? Boolean(fingerStains[i]) : rig.externalBerryForceN > 0.25 || i === 0 || i === 3);
      if (shouldStain && rig.juiceStain < 1) {
        rig.juiceStain = Math.min(1, rig.juiceStain + 0.45);
        this.applyPadStainVisual(rig);
      }
    }
  }

  /**
   * Grip squeeze = the force pressing ONE berry between the thumb and the opposing fingers: per berry
   * min(thumb force, sum of index/middle/ring forces), the balanced part of the pinch (a one-sided push is no
   * squeeze), low-passed like the per-finger contact force. 0 when nothing is squeezed.
   */
  private updatePinchFromContacts(contacts?: ReadonlyArray<DebugContactPoint>): void {
    let squeeze = 0;
    if (contacts) {
      const thumbN = this._pinchThumbN;
      const oppN = this._pinchOppN;
      thumbN.clear();
      oppN.clear();
      for (let i = 0; i < contacts.length; i++) {
        const c = contacts[i];
        const f = Number.isFinite(c.forceN) ? Math.max(0, c.forceN) : 0;
        if (f <= 0) continue;
        if (c.fingerIndex === 3) {
          if (f > (thumbN.get(c.berryId) ?? 0)) thumbN.set(c.berryId, f);
        } else if (c.fingerIndex >= 0 && c.fingerIndex < 3) {
          let o = oppN.get(c.berryId);
          if (!o) {
            o = [0, 0, 0];
            oppN.set(c.berryId, o);
          }
          if (f > o[c.fingerIndex]) o[c.fingerIndex] = f;
        }
      }
      for (const [berryId, t] of thumbN) {
        const o = oppN.get(berryId);
        if (!o) continue;
        const s = Math.min(t, o[0] + o[1] + o[2]);
        if (s > squeeze) squeeze = s;
      }
    }
    // Same low-pass as the per-finger contact force (servo / pad readings are filtered; the soft-body reaction
    // alternates between strain and contact force frame to frame during a slipping tug)
    this.gripSqueezeForceN = this.gripSqueezeForceN * 0.62 + squeeze * 0.38;
    if (this.gripSqueezeForceN < 1e-4) this.gripSqueezeForceN = 0;
    this.externalPinched = this.gripSqueezeForceN >= PINCH_HOLD_MIN_SQUEEZE_N;
  }

  private applyPadStainVisual(rig: FingerRig): void {
    const s = clamp(rig.juiceStain, 0, 1);
    rig.tipPadMat.color.lerpColors(this._basePadColor, this._stainPadColor, s);
    rig.tipPadMat.roughness = 0.78 - s * 0.48;
    rig.tipPadMat.clearcoat = s * 0.62;
    rig.tipPadMat.clearcoatRoughness = 0.22;
    rig.tipPadMat.needsUpdate = true;
  }

  /**
   * Emits CAD-verified full-hull solid colliders for Amazing Hand palm (OBB shells + knuckle ridge),
   * 4 proximal phalanges, and 4 1:1 distal rubber fingertip pads (with fingerIndex & inward padNormal).
   */
  public getSolidColliders(): SolidCollisionPrimitive[] {
    this.group.updateWorldMatrix(true, true);
    const out: SolidCollisionPrimitive[] = [];

    // 1. CAD-verified full-hull palm OBBs + dorsal knuckle ridge (`role: 'palm'`) — encloses >99.5%
    //    of R-Palm_Shell + R-Top_Shell + r_hand_plate + wrist socket so ZERO leaves clip the teal hand!
    this.group.getWorldQuaternion(this._tmpQuat);
    const qTuple: [number, number, number, number] = [
      this._tmpQuat.x,
      this._tmpQuat.y,
      this._tmpQuat.z,
      this._tmpQuat.w,
    ];

    this.palmHullCenter.getWorldPosition(this._tmpPos);
    out.push({
      id: 'hand_palm_hull',
      kind: 'box',
      role: 'palm',
      center: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
      halfExtents: [0.032, 0.053, 0.053],
      quat: qTuple,
    });

    this.palmBaseCenter.getWorldPosition(this._tmpPos);
    out.push({
      id: 'hand_palm_base',
      kind: 'box',
      role: 'palm',
      center: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
      halfExtents: [0.034, 0.046, 0.028],
      quat: qTuple,
    });

    this.knuckleRidgeA.getWorldPosition(this._tmpPos);
    this.knuckleRidgeB.getWorldPosition(this._tmpPosB);
    out.push({
      id: 'hand_knuckle_ridge',
      kind: 'capsule',
      role: 'palm',
      a: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
      b: [this._tmpPosB.x, this._tmpPosB.y, this._tmpPosB.z],
      radius: 0.022,
    });

    // Live opposing pinch pocket center between Index & Thumb rubber pad surfaces so inward padNormal
    // ALWAYS opposes cleanly across every closure (dot = -0.85..-0.93 including deep `curl`)!
    this.fingerRigs.index.tipMarker.getWorldPosition(this._tmpPos);
    this.fingerRigs.thumb.tipMarker.getWorldPosition(this._tmpPosB);
    const liveMid = this._graspCenter
      .addVectors(this._tmpPos, this._tmpPosB)
      .multiplyScalar(0.5);
    const worldPocket = this._tmpV3.copy(GRASP_POCKET_IN_HAND).applyMatrix4(this.group.matrixWorld);
    const closedBlend = clamp((this.getMeanGraspClosure() - 0.30) / 0.35, 0, 1);
    worldPocket.lerp(liveMid, closedBlend);

    // 2. All 4 fingers: 1:1 CAD proximal (`role: 'palm'`) + distal rubber pad (`role: 'finger_pad'`)
    for (let i = 0; i < FINGER_NAMES.length; i++) {
      const name = FINGER_NAMES[i];
      const rig = this.fingerRigs[name];

      rig.proxCapA.getWorldPosition(this._tmpPos);
      rig.proxCapB.getWorldPosition(this._tmpPosB);
      out.push({
        id: rig.proxId,
        kind: 'capsule',
        role: 'palm',
        fingerIndex: rig.fingerIndex,
        a: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
        b: [this._tmpPosB.x, this._tmpPosB.y, this._tmpPosB.z],
        radius: 0.0130,
      });

      rig.distCapA.getWorldPosition(this._tmpPos);
      rig.distCapB.getWorldPosition(this._tmpPosB);
      // Inward grasp normal points from distal pad tip cleanly toward the live opposing grasp pocket
      this._tmpV1.subVectors(worldPocket, this._tmpPosB);
      if (this._tmpV1.lengthSq() > 1e-6) {
        this._tmpV1.normalize();
      } else {
        this._tmpV1.set(0, 1, 0);
      }

      out.push({
        id: rig.distId,
        kind: 'capsule',
        role: 'finger_pad',
        fingerIndex: rig.fingerIndex,
        a: [this._tmpPos.x, this._tmpPos.y, this._tmpPos.z],
        b: [this._tmpPosB.x, this._tmpPosB.y, this._tmpPosB.z],
        radius: DISTAL_PAD_RADIUS_M,
        padNormal: [this._tmpV1.x, this._tmpV1.y, this._tmpV1.z],
      });
    }

    return out;
  }

  /** Fast spine-only world-matrix update for a single finger (7 matrix multiplies; skips visual STLs & rods!) */
  private updateSingleFingerColliderMatrices(rig: FingerRig): void {
    const gMat = this.group.matrixWorld;
    rig.knuckleFrame.updateMatrix();
    rig.knuckleFrame.matrixWorld.multiplyMatrices(gMat, rig.knuckleFrame.matrix);
    rig.abductPivot.updateMatrix();
    rig.abductPivot.matrixWorld.multiplyMatrices(rig.knuckleFrame.matrixWorld, rig.abductPivot.matrix);
    rig.mcpPivot.updateMatrix();
    rig.mcpPivot.matrixWorld.multiplyMatrices(rig.abductPivot.matrixWorld, rig.mcpPivot.matrix);
    rig.proxCapA.updateMatrix();
    rig.proxCapA.matrixWorld.multiplyMatrices(rig.mcpPivot.matrixWorld, rig.proxCapA.matrix);
    rig.proxCapB.updateMatrix();
    rig.proxCapB.matrixWorld.multiplyMatrices(rig.mcpPivot.matrixWorld, rig.proxCapB.matrix);
    rig.pipPivot.updateMatrix();
    rig.pipPivot.matrixWorld.multiplyMatrices(rig.mcpPivot.matrixWorld, rig.pipPivot.matrix);
    rig.distCapA.updateMatrix();
    rig.distCapA.matrixWorld.multiplyMatrices(rig.pipPivot.matrixWorld, rig.distCapA.matrix);
    rig.distCapB.updateMatrix();
    rig.distCapB.matrixWorld.multiplyMatrices(rig.pipPivot.matrixWorld, rig.distCapB.matrix);
  }

  /** Fast spine-only world-matrix update for palm + all 4 fingers (skips servos, horns, rods & visual STLs!) */
  public updateColliderMatrices(): void {
    this.group.updateMatrix();
    if (this.group.parent) {
      this.group.matrixWorld.multiplyMatrices(this.group.parent.matrixWorld, this.group.matrix);
    } else {
      this.group.matrixWorld.copy(this.group.matrix);
    }
    const gMat = this.group.matrixWorld;
    this.palmHullCenter.updateMatrix();
    this.palmHullCenter.matrixWorld.multiplyMatrices(gMat, this.palmHullCenter.matrix);
    this.palmBaseCenter.updateMatrix();
    this.palmBaseCenter.matrixWorld.multiplyMatrices(gMat, this.palmBaseCenter.matrix);
    this.knuckleRidgeA.updateMatrix();
    this.knuckleRidgeA.matrixWorld.multiplyMatrices(gMat, this.knuckleRidgeA.matrix);
    this.knuckleRidgeB.updateMatrix();
    this.knuckleRidgeB.matrixWorld.multiplyMatrices(gMat, this.knuckleRidgeB.matrix);

    for (let i = 0; i < FINGER_NAMES.length; i++) {
      this.updateSingleFingerColliderMatrices(this.fingerRigs[FINGER_NAMES[i]]);
    }
  }

  /** Zero-allocation rigid collision primitive filler for fast arm sweep/bisection */
  public fillRigidPrimitives(pool: RigidColliderPool, skipMatrixUpdate = false): void {
    if (!skipMatrixUpdate) {
      this.updateColliderMatrices();
    }
    this._tmpQuat.setFromRotationMatrix(this.group.matrixWorld);

    // Element-array pushes (no per-call double boxing in the per-sub-step refresh)
    const q = this._tmpQuat;
    pool.pushBoxElems('hand_palm_hull', 'palm', -1, this.palmHullCenter.matrixWorld.elements, 0.032, 0.053, 0.053, q);
    pool.pushBoxElems('hand_palm_base', 'palm', -1, this.palmBaseCenter.matrixWorld.elements, 0.034, 0.046, 0.028, q);
    pool.pushCapsuleElems(
      'hand_knuckle_ridge',
      'palm',
      -1,
      this.knuckleRidgeA.matrixWorld.elements,
      this.knuckleRidgeB.matrixWorld.elements,
      0.022,
    );

    for (let i = 0; i < FINGER_NAMES.length; i++) {
      const rig = this.fingerRigs[FINGER_NAMES[i]];
      pool.pushCapsuleElems(
        rig.proxId,
        'palm',
        rig.fingerIndex,
        rig.proxCapA.matrixWorld.elements,
        rig.proxCapB.matrixWorld.elements,
        0.0130,
      );
      pool.pushCapsuleElems(
        rig.distId,
        'finger_pad',
        rig.fingerIndex,
        rig.distCapA.matrixWorld.elements,
        rig.distCapB.matrixWorld.elements,
        DISTAL_PAD_RADIUS_M,
      );
    }
  }

  /**
   * Evaluates a single finger's proximal + distal capsules against rigid obstacles (zero allocations).
   * `guardMode`: 0 = plain max, 1 = begin the per-pair guard at this (start) pose, 2 = guarded sample.
   */
  private evalFingerRigidPenetration(
    rig: FingerRig,
    rigidObstacles: RigidColliderPool,
    outHit: RigidContactHit,
    guardMode: 0 | 1 | 2 = 0,
  ): number {
    this.applyFingerKinematics(rig, true);
    this.updateSingleFingerColliderMatrices(rig);

    this._fingerRigidPool.clear();
    this._fingerRigidPool.pushCapsuleElems(
      rig.proxId,
      'palm',
      rig.fingerIndex,
      rig.proxCapA.matrixWorld.elements,
      rig.proxCapB.matrixWorld.elements,
      0.0130,
    );
    this._fingerRigidPool.pushCapsuleElems(
      rig.distId,
      'finger_pad',
      rig.fingerIndex,
      rig.distCapA.matrixWorld.elements,
      rig.distCapB.matrixWorld.elements,
      DISTAL_PAD_RADIUS_M,
    );

    if (guardMode === 1) return this._fingerGuard.begin(this._fingerRigidPool, rigidObstacles, outHit, false);
    if (guardMode === 2) return this._fingerGuard.evaluate(this._fingerRigidPool, rigidObstacles, outHit);
    return evalRobotPoolVsRigidObstacles(this._fingerRigidPool, rigidObstacles, outHit);
  }

  public getLastFingerRigidHit(): RigidContactHit {
    return this._lastFingerRigidHit;
  }

  /**
   * Last update(): whether a rigid stop limited any finger (`contact`), plus the net lever-weighted travel (m)
   * the fingers achieved toward their commanded targets after the opposing-pad clamp (`progressM`) vs. what their
   * servos proposed (`proposedM`) — feeds the assembly's stall timer.
   */
  public getLastFingerRigidMotion(): {
    readonly contact: boolean;
    readonly progressM: number;
    readonly proposedM: number;
  } {
    return this._fingerRigidMotion;
  }

  public update(dt: number, rigidObstacles?: RigidColliderPool): void {
    const safeDt = Math.min(Math.max(dt, 0.001), 0.05);
    let totalForce = 0;
    let maxBerryContactForce = 0;
    const hasRigid = rigidObstacles !== undefined && rigidObstacles.count > 0;
    this._lastFingerRigidHit.maxPenetrationM = 0;
    this._lastFingerRigidHit.contactRole = null;
    this._lastFingerRigidHit.contactLink = null;
    this._lastFingerRigidHit.contactObstacleId = null;
    const motion = this._fingerRigidMotion;
    motion.contact = false;
    motion.progressM = 0;
    motion.proposedM = 0;
    if (hasRigid) {
      this.group.updateWorldMatrix(true, false);
    }

    // 1. Sample Rapier3D + real viscoelastic berry contact forces + apply closed-loop compliant servo yielding
    for (let fi = 0; fi < FINGER_NAMES.length; fi++) {
      const name = FINGER_NAMES[fi];
      const rig = this.fingerRigs[name];
      const prevFlex = rig.flex;
      const prevAbduct = rig.abduct;
      this._fingerStartFlex[fi] = prevFlex;
      this._fingerStartAbduct[fi] = prevAbduct;
      // Rapier contacts of this finger's colliders, split by what they touch: berry bodies, canes (corrected for the
      // 5 mm capsule inflation, see CANE_CONTACT_STIFFNESS_N_PER_M) and everything else (terrain, bin, loose bodies)
      let fOtherRapier = 0;
      let fBerryRapier = 0;

      if (this.physics && this.physics.ready) {
        for (let ck = 0; ck < 2; ck++) {
          const col = ck === 0 ? rig.distCollider : rig.proxCollider;
          if (!col) continue;
          const lever = ck === 0 ? 1 : 0.45;
          const contacts = this.physics.getContactsForCollider(col.handle);
          for (let ci = 0; ci < contacts.length; ci++) {
            const c = contacts[ci];
            const other = c.colliderA === col.handle ? c.tagB : c.tagA;
            if (other?.kind === 'berry') {
              fBerryRapier += c.estimatedForceN * (ck === 0 ? 1 : 0.35);
            } else if (other?.kind === 'cane') {
              const realOverlapM = c.penetration - CANE_RAPIER_INFLATION_M;
              if (realOverlapM > -CANE_SOLVER_SKIN_M) {
                fOtherRapier +=
                  (CANE_TOUCH_N + CANE_CONTACT_STIFFNESS_N_PER_M * Math.max(0, realOverlapM + CANE_SOLVER_SKIN_M)) *
                  lever;
              }
            } else {
              fOtherRapier += c.estimatedForceN * lever;
            }
          }
        }
      }

      // Real viscoelastic soft-body berry force from @plant-physics takes priority (eliminates noisy Rapier rigid spikes!)
      const fBerry = this.hasExternalBerryFeedback ? rig.externalBerryForceN : fBerryRapier;
      const fTotalSample = fBerry + fOtherRapier;

      // Smooth contact force filter (total includes cane brushing for realistic servo load telemetry)
      rig.contactForceN = rig.contactForceN * 0.62 + fTotalSample * 0.38;
      if (fBerry > maxBerryContactForce) maxBerryContactForce = fBerry;

      // Hard Non-Penetration Compliant Finger Stop + SCS0009 Torque-Limiting Cushion:
      // 1. Force cushion (active even without depth feedback): halts inward closing at yieldThreshN
      const yieldThreshN = 2.40 * Math.pow(1.0 - rig.compliance, 1.65) + 0.34;
      const maxYield = clamp(rig.compliance * 0.045, 0.005, 0.045);
      let propYield = 0;
      if (rig.targetFlex > 0.32 && fBerry > yieldThreshN) {
        const excess = fBerry - yieldThreshN;
        const yieldRate = (0.45 + rig.compliance * 1.1) * excess;
        rig.compliantYieldOffset = clamp(rig.compliantYieldOffset + yieldRate * safeDt, 0, maxYield);
        propYield = clamp(excess * (rig.compliance * 0.03), 0, maxYield * 0.5);
      } else if (rig.targetFlex <= 0.30 || fBerry < yieldThreshN * 0.68) {
        rig.compliantYieldOffset = clamp(rig.compliantYieldOffset - 0.50 * safeDt, 0, maxYield);
      } else {
        rig.compliantYieldOffset = clamp(rig.compliantYieldOffset, 0, maxYield);
      }

      // 2. Hard geometric surface-stop from per-finger berry penetration depth (m):
      //    Stops every rubber pad cleanly against the compressed berry surface — even for off-center
      //    or neighbor berries — so compliant grasps (c >= 0.75) stay <= 2.5 mm and stiff crush (c = 0.05)
      //    stops cleanly at <= 4.5–5.0 mm without ever slicing through berry drupelets!
      const depthM = rig.externalContactDepthM;
      const cClamped = clamp(rig.compliance, 0, 1);
      const maxAllowedDepthM =
        cClamped >= 0.75
          ? THREE.MathUtils.lerp(0.0020, 0.0015, (cClamped - 0.75) / 0.25)
          : cClamped >= 0.25
            ? THREE.MathUtils.lerp(0.0034, 0.0020, (cClamped - 0.25) / 0.50)
            : THREE.MathUtils.lerp(0.0044, 0.0034, cClamped / 0.25);
      const leverArmM = name === 'thumb' ? THUMB_FLEX_LEVER_M : FINGER_FLEX_LEVER_M;
      const hasSurfaceContact = depthM > 0.00015 || fBerry > 0.015;

      if (rig.targetFlex > 0.20 && depthM > maxAllowedDepthM) {
        const excessM = depthM - maxAllowedDepthM;
        // Immediate damped geometric projection (0.78 < 1.0 -> zero oscillation, never backs into empty air!)
        const directBackoff = clamp((excessM / leverArmM) * 0.78, 0, 0.14);
        rig.flex = Math.max(0.12, rig.flex - directBackoff);
        rig.contactStopOffset = clamp(
          Math.max(rig.contactStopOffset, rig.targetFlex - rig.flex),
          0,
          0.68,
        );
      } else if (rig.targetFlex <= 0.24 || depthM < maxAllowedDepthM * 0.72) {
        rig.contactStopOffset = Math.max(0, rig.contactStopOffset - 0.65 * safeDt);
      }

      let effectiveTargetFlex = clamp(
        rig.targetFlex - rig.compliantYieldOffset - rig.contactStopOffset - propYield,
        0,
        1,
      );

      // Instant non-penetration inward halt once pad reaches compressed berry surface
      if (rig.targetFlex > 0.20 && hasSurfaceContact) {
        if (
          depthM >= maxAllowedDepthM * 0.86 ||
          (rig.compliance >= 0.55 && fBerry >= yieldThreshN)
        ) {
          if (effectiveTargetFlex > rig.flex) {
            effectiveTargetFlex = rig.flex;
          }
        }
      }

      // Brisk Feetech SCS0009 response in free air (14.5 fingers, 10.2 thumb so opposing pads arrive
      // synchronously at the berry equator without thumb prematurely lifting the berry before index arrives!),
      // soft-landing speed (6.5) once touching berry skin so a single frame never leaps into drupelets!
      const isClosingInward = effectiveTargetFlex > rig.flex;
      const freeAirSpeed = name === 'thumb' && isClosingInward ? 10.2 : 14.5;
      const speed = hasSurfaceContact && isClosingInward ? 6.5 : freeAirSpeed;
      const step = 1.0 - Math.exp(-speed * safeDt);
      let deltaFlex = (effectiveTargetFlex - rig.flex) * step;
      if (hasSurfaceContact && deltaFlex > 0) {
        // Cap inward closing to <= 1.5 mm/frame once in berry contact
        const maxInwardStep = 0.012;
        if (deltaFlex > maxInwardStep) deltaFlex = maxInwardStep;
      }
      const nextFlex = clamp(rig.flex + deltaFlex, 0, 1);
      let nextAbduct = rig.abduct + (rig.targetAbduct - rig.abduct) * step;
      let finalFlex = nextFlex;
      if (Math.abs(effectiveTargetFlex - finalFlex) < 0.002 && !(hasSurfaceContact && isClosingInward)) {
        finalFlex = effectiveTargetFlex;
      }
      if (Math.abs(rig.targetAbduct - nextAbduct) < 0.002) nextAbduct = rig.targetAbduct;

      // 3. Per-finger rigid-obstacle non-penetration stop (sub-stepped sweep + 6-iteration bisection, <= 0.5 mm!)
      let hitRigidSurface = false;
      if (hasRigid && rigidObstacles) {
        const dFlex = Math.abs(finalFlex - prevFlex);
        const dAbd = Math.abs(nextAbduct - prevAbduct);
        if (dFlex > 1e-5 || dAbd > 1e-5) {
          rig.flex = prevFlex;
          rig.abduct = prevAbduct;
          // Per-(capsule, obstacle) non-deepening acceptance (mirrors the arm sweep): a finger already touching a
          // rigid surface may always open or slide off it, but no capsule can push further into any obstacle than
          // where that pair started — and a deep pair never licenses the other capsule to sink elsewhere.
          this.evalFingerRigidPenetration(rig, rigidObstacles, this._fingerRigidHit, 1);
          const guard = this._fingerGuard;
          const abdLeverM = name === 'thumb' ? THUMB_ABDUCT_LEVER_M : FINGER_ABDUCT_LEVER_M;
          const proposedM = dFlex * leverArmM + dAbd * abdLeverM;
          motion.proposedM += proposedM;
          const sweepSteps = Math.max(
            1,
            Math.min(FINGER_MAX_SWEEP_SUBSTEPS, Math.ceil(proposedM / FINGER_SWEEP_STEP_M)),
          );

          let blocked = false;
          let tLo = 0;
          let tHi = 1;
          let hitRole: string | null = null;
          let hitLink: string | null = null;
          let hitObstacle: string | null = null;

          for (let s = 1; s <= sweepSteps; s++) {
            const frac = s / sweepSteps;
            rig.flex = prevFlex + (finalFlex - prevFlex) * frac;
            rig.abduct = prevAbduct + (nextAbduct - prevAbduct) * frac;
            this.evalFingerRigidPenetration(rig, rigidObstacles, this._fingerRigidHit, 2);
            if (guard.violated) {
              blocked = true;
              tLo = (s - 1) / sweepSteps;
              tHi = frac;
              hitRole = guard.violHit.contactRole;
              hitLink = guard.violHit.contactLink;
              hitObstacle = guard.violHit.contactObstacleId;
              break;
            }
            guard.accept();
          }

          if (blocked) {
            for (let b = 0; b < 6; b++) {
              const tMid = 0.5 * (tLo + tHi);
              rig.flex = prevFlex + (finalFlex - prevFlex) * tMid;
              rig.abduct = prevAbduct + (nextAbduct - prevAbduct) * tMid;
              this.evalFingerRigidPenetration(rig, rigidObstacles, this._fingerRigidHit, 2);
              if (guard.violated) {
                tHi = tMid;
                hitRole = guard.violHit.contactRole;
                hitLink = guard.violHit.contactLink;
                hitObstacle = guard.violHit.contactObstacleId;
              } else {
                guard.accept();
                tLo = tMid;
              }
            }
            finalFlex = prevFlex + (finalFlex - prevFlex) * tLo;
            nextAbduct = prevAbduct + (nextAbduct - prevAbduct) * tLo;
            rig.flex = finalFlex;
            rig.abduct = nextAbduct;
            const penStop = this.evalFingerRigidPenetration(rig, rigidObstacles, this._fingerRigidHit);
            hitRigidSurface = true;
            motion.contact = true;
            if (rig.targetFlex > finalFlex) {
              rig.contactStopOffset = clamp(
                Math.max(rig.contactStopOffset, rig.targetFlex - finalFlex),
                0,
                0.68,
              );
            }
            if (penStop > this._lastFingerRigidHit.maxPenetrationM || !this._lastFingerRigidHit.contactRole) {
              this._lastFingerRigidHit.maxPenetrationM = penStop;
              this._lastFingerRigidHit.contactRole = hitRole;
              this._lastFingerRigidHit.contactLink = hitLink;
              this._lastFingerRigidHit.contactObstacleId = hitObstacle;
            }
          }
        }
      }

      rig.flex = finalFlex;
      rig.abduct = nextAbduct;
      if (hitRigidSurface) {
        rig.contactForceN = Math.max(rig.contactForceN, 2.2);
      }
      totalForce += rig.contactForceN;

      // Simulated differential Feetech SCS0009 servo current/load feedback [s0, s1] (zero allocations)
      const baseLoad = 0.05 + rig.flex * 0.11 + Math.abs(rig.targetFlex - rig.flex) * 0.35;
      // Load follows the finger's actual contact force (a held berry loads only the fingers that touch it; the old
      // flat "held" bonus on every flexed finger read as contact on fingers that touched nothing)
      const contactLoad = clamp(rig.contactForceN * (0.34 - rig.compliance * 0.10), 0, 0.88);
      const diffBias = rig.abduct * 0.07;
      const rigidSpike = hitRigidSurface ? 0.92 : 0;
      rig.servoLoads[0] = Math.max(rigidSpike, clamp(baseLoad + contactLoad + diffBias, 0, 1));
      rig.servoLoads[1] = Math.max(rigidSpike, clamp(baseLoad + contactLoad - diffBias, 0, 1));

      this.applyFingerKinematics(rig);
    }

    // 2. Finger-to-thumb self-collision clamp so opposing pads never clip through each other on empty air or thin squished fruit!
    //    (rigid-aware: never opens a finger backward into a rigid obstacle it is resting against)
    this.resolveFingerSelfCollision(hasRigid ? rigidObstacles : undefined);

    // Net lever-weighted finger travel toward the commanded targets, measured AFTER the opposing-pad clamp and
    //    ratcheted against each digit's best approach so far: a closed digit that steps in and is pushed straight
    //    back (every frame, or every other frame at high FPS) made no progress — else a closed hand would look
    //    "busy" forever and a pinned arm could never confirm its rigid stall
    if (hasRigid) {
      let progressM = 0;
      for (let fi = 0; fi < FINGER_NAMES.length; fi++) {
        const rig = this.fingerRigs[FINGER_NAMES[fi]];
        const isThumb = FINGER_NAMES[fi] === 'thumb';
        const flexLeverM = isThumb ? THUMB_FLEX_LEVER_M : FINGER_FLEX_LEVER_M;
        const abdLeverM = isThumb ? THUMB_ABDUCT_LEVER_M : FINGER_ABDUCT_LEVER_M;
        if (rig.targetFlex !== this._fingerBestTgtFlex[fi] || rig.targetAbduct !== this._fingerBestTgtAbduct[fi]) {
          // New commanded target: re-arm the ratchet at this frame's start pose
          this._fingerBestTgtFlex[fi] = rig.targetFlex;
          this._fingerBestTgtAbduct[fi] = rig.targetAbduct;
          this._fingerBestErrM[fi] =
            Math.abs(rig.targetFlex - this._fingerStartFlex[fi]) * flexLeverM +
            Math.abs(rig.targetAbduct - this._fingerStartAbduct[fi]) * abdLeverM;
        }
        const errM =
          Math.abs(rig.targetFlex - rig.flex) * flexLeverM + Math.abs(rig.targetAbduct - rig.abduct) * abdLeverM;
        if (errM < this._fingerBestErrM[fi]) {
          progressM += this._fingerBestErrM[fi] - errM;
          this._fingerBestErrM[fi] = errM;
        }
      }
      motion.progressM = progressM;
    }

    // Grip squeeze = actual contact squeeze (never a closure-derived "commanded" force: an empty close used to read
    // 0.54-0.61 N). With plant feedback it is set per berry in setExternalFingerContacts; without it (no plant
    // module) it is the balanced thumb-vs-opposing part of the per-finger berry forces.
    this.totalContactForceN = totalForce;
    if (!this.hasExternalBerryFeedback) {
      const opp = Math.max(
        this.fingerRigs.index.contactForceN,
        this.fingerRigs.middle.contactForceN,
        this.fingerRigs.ring.contactForceN,
      );
      this.gripSqueezeForceN = maxBerryContactForce > 0.01 ? Math.min(this.fingerRigs.thumb.contactForceN, opp) : 0;
    }
  }

  /**
   * Hard opposing-pad self-collision projection: ensures thumb distal pad never penetrates
   * opposing index, middle, or ring distal pads when closing on empty air or deeply squished fruit.
   * When rigid obstacles are present, a finger's dorsal backoff is reverted if it would push that
   * finger deeper into a rigid surface (e.g. back of the hand resting against a bin wall).
   */
  private resolveFingerSelfCollision(rigidObstacles?: RigidColliderPool): void {
    const thumbRig = this.fingerRigs.thumb;
    if (thumbRig.flex < 0.32) return;

    const minDistSq = MIN_OPPOSING_PAD_CENTER_DIST_M * MIN_OPPOSING_PAD_CENTER_DIST_M;
    const combinedLeverM = 0.094 + 0.123;
    const hasRigid = rigidObstacles !== undefined && rigidObstacles.count > 0;

    for (let pass = 0; pass < 3; pass++) {
      this.group.updateWorldMatrix(true, true);
      thumbRig.distCapA.getWorldPosition(this._tmpPos);
      thumbRig.distCapB.getWorldPosition(this._tmpPosB);

      let adjusted = false;
      for (let i = 0; i < OPPOSING_FINGER_NAMES.length; i++) {
        const fRig = this.fingerRigs[OPPOSING_FINGER_NAMES[i]];
        if (fRig.flex < 0.32) continue;

        fRig.distCapA.getWorldPosition(this._tmpPosC);
        fRig.distCapB.getWorldPosition(this._tmpPosD);
        const dSq = segmentSegmentDistSq(
          this._tmpPos,
          this._tmpPosB,
          this._tmpPosC,
          this._tmpPosD,
        );
        if (dSq < minDistSq) {
          const dist = Math.sqrt(Math.max(0, dSq));
          const overlapM = MIN_OPPOSING_PAD_CENTER_DIST_M - dist;
          const df = clamp((overlapM / combinedLeverM) * 0.85, 0.002, 0.08);
          const oldF = fRig.flex;
          const oldT = thumbRig.flex;

          // Per-(capsule, obstacle) guard: revert a finger's/thumb's backoff if it pushes ANY of its capsules
          // deeper into ANY rigid obstacle than that pair already was (each digit is checked on its own)
          if (hasRigid && rigidObstacles) {
            this.evalFingerRigidPenetration(fRig, rigidObstacles, this._fingerRigidHit, 1);
            fRig.flex = Math.max(0.24, oldF - df);
            this.evalFingerRigidPenetration(fRig, rigidObstacles, this._fingerRigidHit, 2);
            if (this._fingerGuard.violated) fRig.flex = oldF;
            this.evalFingerRigidPenetration(thumbRig, rigidObstacles, this._fingerRigidHit, 1);
            thumbRig.flex = Math.max(0.24, oldT - df);
            this.evalFingerRigidPenetration(thumbRig, rigidObstacles, this._fingerRigidHit, 2);
            if (this._fingerGuard.violated) thumbRig.flex = oldT;
          } else {
            fRig.flex = Math.max(0.24, oldF - df);
            thumbRig.flex = Math.max(0.24, oldT - df);
          }

          this.applyFingerKinematics(fRig);
          this.applyFingerKinematics(thumbRig);
          if (fRig.flex !== oldF || thumbRig.flex !== oldT) adjusted = true;
        }
      }
      if (!adjusted) break;
    }
  }

  public syncPhysics(): void {
    if (!this.physics || !this.physics.ready) return;
    if (!this.palmBody) {
      this.initPhysicsColliders();
    }
    this.group.updateWorldMatrix(true, true);

    if (this.palmBody) {
      this.palmAnchor.getWorldPosition(this._tmpPos);
      this.palmAnchor.getWorldQuaternion(this._tmpQuat);
      this.palmBody.setNextKinematicTranslation({
        x: this._tmpPos.x,
        y: this._tmpPos.y,
        z: this._tmpPos.z,
      });
      this.palmBody.setNextKinematicRotation({
        x: this._tmpQuat.x,
        y: this._tmpQuat.y,
        z: this._tmpQuat.z,
        w: this._tmpQuat.w,
      });
    }

    for (const name of FINGER_NAMES) {
      const rig = this.fingerRigs[name];
      if (rig.proxBody) {
        rig.proxColliderAnchor.getWorldPosition(this._tmpPos);
        rig.proxColliderAnchor.getWorldQuaternion(this._tmpQuat);
        rig.proxBody.setNextKinematicTranslation({
          x: this._tmpPos.x,
          y: this._tmpPos.y,
          z: this._tmpPos.z,
        });
        rig.proxBody.setNextKinematicRotation({
          x: this._tmpQuat.x,
          y: this._tmpQuat.y,
          z: this._tmpQuat.z,
          w: this._tmpQuat.w,
        });
      }
      if (rig.distBody) {
        rig.distColliderAnchor.getWorldPosition(this._tmpPos);
        rig.distColliderAnchor.getWorldQuaternion(this._tmpQuat);
        rig.distBody.setNextKinematicTranslation({
          x: this._tmpPos.x,
          y: this._tmpPos.y,
          z: this._tmpPos.z,
        });
        rig.distBody.setNextKinematicRotation({
          x: this._tmpQuat.x,
          y: this._tmpQuat.y,
          z: this._tmpQuat.z,
          w: this._tmpQuat.w,
        });
      }
    }
  }

  public getMeanGraspClosure(): number {
    // Weighted toward primary pinching/cupping triad (index, middle, thumb)
    const idx = this.fingerRigs.index.flex;
    const mid = this.fingerRigs.middle.flex;
    const rng = this.fingerRigs.ring.flex;
    const thm = this.fingerRigs.thumb.flex;
    return clamp(idx * 0.34 + mid * 0.24 + rng * 0.10 + thm * 0.32, 0, 1);
  }

  public getCompliance(): number {
    return this.globalCompliance;
  }

  public getSqueezeForceN(): number {
    return this.gripSqueezeForceN;
  }

  public getFingertipPositions(): Record<FingerName, THREE.Vector3> {
    this.group.updateWorldMatrix(true, true);
    return {
      index: this.fingerRigs.index.tipMarker.getWorldPosition(new THREE.Vector3()),
      middle: this.fingerRigs.middle.tipMarker.getWorldPosition(new THREE.Vector3()),
      ring: this.fingerRigs.ring.tipMarker.getWorldPosition(new THREE.Vector3()),
      thumb: this.fingerRigs.thumb.tipMarker.getWorldPosition(new THREE.Vector3()),
    };
  }

  /**
   * World-space anatomical pocket (`GRASP_POCKET_IN_HAND` = the IK tool point GRASP_CENTER_IN_WRIST_ROLL),
   * independent of finger closure: the point the arm IK actually drives to the commanded target.
   */
  public getIKPocketWorldPos(out: THREE.Vector3): THREE.Vector3 {
    this.group.updateWorldMatrix(true, false);
    return out.copy(GRASP_POCKET_IN_HAND).applyMatrix4(this.group.matrixWorld);
  }

  /**
   * World-space center of the opposing fingertip rubber-pad pocket (`GRASP_POCKET_IN_HAND`),
   * aligned dead-center between closed Index and Thumb pads so berries sit physically nestled
   * between the pads with ZERO floating offset.
   */
  public getGraspCenterWorldPos(out?: THREE.Vector3): THREE.Vector3 {
    const dest = out ?? new THREE.Vector3();
    this.group.updateWorldMatrix(true, true);

    const anatomical = this._tmpV1.copy(GRASP_POCKET_IN_HAND).applyMatrix4(this.group.matrixWorld);
    const closure = this.getMeanGraspClosure();
    if (closure < 0.35) {
      return dest.copy(anatomical);
    }

    // When closing/closed, blend cleanly with live midpoint of opposing Index & Thumb pads
    this.fingerRigs.index.tipMarker.getWorldPosition(this._tmpPos);
    this.fingerRigs.thumb.tipMarker.getWorldPosition(this._tmpPosB);
    const liveMid = this._graspCenter
      .addVectors(this._tmpPos, this._tmpPosB)
      .multiplyScalar(0.5);

    const blend = clamp((closure - 0.35) / 0.45, 0, 0.65);
    dest.lerpVectors(anatomical, liveMid, blend);
    return dest;
  }

  public getState(): AmazingHandState {
    const tips = this.getFingertipPositions();
    const gc = this.getGraspCenterWorldPos(new THREE.Vector3());

    const fingers = {} as Record<FingerName, FingerState>;
    for (const name of FINGER_NAMES) {
      const r = this.fingerRigs[name];
      const tip = tips[name];
      fingers[name] = {
        name,
        flex: r.flex,
        abduct: r.abduct,
        targetFlex: r.targetFlex,
        targetAbduct: r.targetAbduct,
        servoLoads: [r.servoLoads[0], r.servoLoads[1]],
        compliance: r.compliance,
        contactForceN: r.contactForceN,
        tipWorldPos: [tip.x, tip.y, tip.z],
      };
    }

    return {
      fingers,
      preset: this.preset,
      compliance: this.globalCompliance,
      graspCenterWorldPos: [gc.x, gc.y, gc.z],
      heldBerryId: this.heldBerryId,
      totalContactForceN: this.totalContactForceN,
      gripSqueezeForceN: this.gripSqueezeForceN,
    };
  }

  /**
   * Sensor-only Feetech SCS0009 tactile telemetry (strictly zero oracle berry IDs!).
   * Infers per-finger contact & object holding purely from fingertip contact forces
   * and differential SCS0009 micro-servo holding current loads.
   */
  public getTactileTelemetry(): {
    fingerContacts: [boolean, boolean, boolean, boolean];
    maxFingerLoad: number;
    isHoldingObject: boolean;
  } {
    const contacts: [boolean, boolean, boolean, boolean] = [false, false, false, false];
    let maxLoad = 0;

    for (let i = 0; i < FINGER_NAMES.length; i++) {
      const rig = this.fingerRigs[FINGER_NAMES[i]];
      const peakServoLoad = Math.max(rig.servoLoads[0], rig.servoLoads[1]);
      if (peakServoLoad > maxLoad) maxLoad = peakServoLoad;
      // Physical contact force on this finger (berry, pressed cane, rigid stop, loose body)
      contacts[i] = rig.contactForceN >= FINGER_CONTACT_FORCE_N;
    }

    // Holding = a berry carried in the hand, or one squeezed between the thumb and an opposing finger (the same
    // berry, >= PINCH_HOLD_MIN_SQUEEZE_N). Without plant feedback: opposing finger contacts on a closing hand.
    const closure = this.getMeanGraspClosure();
    const isHoldingObject =
      this.heldBerryId !== null ||
      (this.hasExternalBerryFeedback
        ? this.externalPinched
        : closure >= 0.32 && contacts[3] && (contacts[0] || contacts[1] || contacts[2]));

    return {
      fingerContacts: contacts,
      maxFingerLoad: Number(maxLoad.toFixed(3)),
      isHoldingObject,
    };
  }

  /** Instantaneously set finger angles for Read-Only Trace Replay scrubbing */
  public setImmediateFingers(
    fingers: ReadonlyArray<{ flex: number; abduct: number }>,
  ): void {
    for (let i = 0; i < FINGER_NAMES.length && i < fingers.length; i++) {
      const rig = this.fingerRigs[FINGER_NAMES[i]];
      rig.flex = clamp(fingers[i].flex, 0, 1);
      rig.targetFlex = rig.flex;
      rig.abduct = clamp(fingers[i].abduct, -1, 1);
      rig.targetAbduct = rig.abduct;
      this.applyFingerKinematics(rig);
    }
  }

  public isCadLoaded(): boolean {
    return this.cadLoadedCount >= 3;
  }

  public reset(): void {
    this.heldBerryId = null;
    this.totalContactForceN = 0;
    this.gripSqueezeForceN = 0;
    this.externalPinched = false;
    this._fingerRigidMotion.contact = false;
    this._fingerRigidMotion.progressM = 0;
    this._fingerRigidMotion.proposedM = 0;
    this._fingerBestTgtFlex.fill(Number.NaN);
    this._fingerBestTgtAbduct.fill(Number.NaN);
    this.setPreset('open', 1.0, 0.75);
    for (const name of FINGER_NAMES) {
      const r = this.fingerRigs[name];
      r.flex = r.targetFlex;
      r.abduct = r.targetAbduct;
      r.compliantYieldOffset = 0;
      r.contactStopOffset = 0;
      r.contactForceN = 0;
      r.externalBerryForceN = 0;
      r.externalContactDepthM = 0;
      if (r.juiceStain > 0) {
        r.juiceStain = 0;
        this.applyPadStainVisual(r);
      }
      r.servoLoads = [0.05, 0.05];
      this.applyFingerKinematics(r);
    }
  }

  public dispose(): void {
    if (this.physics && this.physics.ready) {
      if (this.palmBody) this.physics.removeRigidBody(this.palmBody);
      for (const name of FINGER_NAMES) {
        const r = this.fingerRigs[name];
        if (r.proxBody) this.physics.removeRigidBody(r.proxBody);
        if (r.distBody) this.physics.removeRigidBody(r.distBody);
      }
    }
    for (const name of FINGER_NAMES) {
      this.fingerRigs[name].tipPadMat.dispose();
    }
    this.tpuVertexColorMat.dispose();
    for (const g of this.geometries) g.dispose();
    this.geometries.length = 0;
  }
}
