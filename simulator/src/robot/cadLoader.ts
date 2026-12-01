import * as THREE from 'three';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';

/**
 * Cached STL CAD Mesh Loader with graceful procedural fallback support.
 *
 * Loads official SO-101 meshes from `/assets/cad/so101/*.stl` and official
 * Pollen Robotics Amazing Hand + SO-ARM interface meshes from
 * `/assets/cad/amazing_hand/*.stl`.
 *
 * Every mesh request is deduplicated and never throws — if a mesh is absent
 * or offline, `loadStlGeometry` resolves `null` so procedural fallback geometry
 * stays active seamlessly.
 */

export interface StlLoadOptions {
  /** Uniform scale multiplier (e.g., 0.001 for mm-authored STLs) */
  scale?: number;
  /** Center bounding box at origin after scaling */
  center?: boolean;
  /** Compute smooth vertex normals */
  computeNormals?: boolean;
}

const loader = new STLLoader();
const geometryCache = new Map<string, Promise<THREE.BufferGeometry | null>>();

function cacheKey(url: string, opts?: StlLoadOptions): string {
  return `${url}|s=${opts?.scale ?? 1}|c=${opts?.center ? 1 : 0}`;
}

/**
 * Generate planar/triplanar-like UVs on STL BufferGeometries so our procedural
 * FDM layer-line and soft-TPU micro-pebble normal/roughness maps render crisply!
 */
function ensureBoxProjectedUVs(geometry: THREE.BufferGeometry, uvScale = 12.0): void {
  if (geometry.attributes.uv) return;
  const pos = geometry.attributes.position;
  const norm = geometry.attributes.normal;
  if (!pos) return;

  const uvs = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);

    let nx = 0;
    let ny = 1;
    let nz = 0;
    if (norm) {
      nx = Math.abs(norm.getX(i));
      ny = Math.abs(norm.getY(i));
      nz = Math.abs(norm.getZ(i));
    }

    // Box projection aligned with dominant normal so FDM lines flow cleanly
    if (nx >= ny && nx >= nz) {
      uvs[i * 2] = z * uvScale;
      uvs[i * 2 + 1] = y * uvScale;
    } else if (ny >= nx && ny >= nz) {
      uvs[i * 2] = x * uvScale;
      uvs[i * 2 + 1] = z * uvScale;
    } else {
      uvs[i * 2] = x * uvScale;
      uvs[i * 2 + 1] = y * uvScale;
    }
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
}

export function loadStlGeometry(
  url: string,
  opts?: StlLoadOptions,
): Promise<THREE.BufferGeometry | null> {
  const key = cacheKey(url, opts);
  const existing = geometryCache.get(key);
  if (existing) return existing;

  const promise = new Promise<THREE.BufferGeometry | null>((resolve) => {
    if (typeof fetch === 'undefined') {
      resolve(null);
      return;
    }
    loader.load(
      url,
      (geom) => {
        try {
          if (opts?.scale && opts.scale !== 1) {
            geom.scale(opts.scale, opts.scale, opts.scale);
          }
          if (opts?.center) {
            geom.center();
          }
          if (opts?.computeNormals !== false) {
            geom.computeVertexNormals();
          }
          ensureBoxProjectedUVs(geom, 14.0);
          geom.computeBoundingBox();
          geom.computeBoundingSphere();
          resolve(geom);
        } catch {
          resolve(null);
        }
      },
      undefined,
      () => {
        resolve(null);
      },
    );
  });

  geometryCache.set(key, promise);
  return promise;
}

/**
 * Helper to asynchronously mount an STL mesh inside a target group and swap out
 * a procedural fallback group once the real CAD geometry is ready.
 */
export function attachStlWithFallback(params: {
  url: string;
  parent: THREE.Object3D;
  material: THREE.Material;
  fallback?: THREE.Object3D;
  position?: [number, number, number];
  rpy?: [number, number, number];
  quaternion?: [number, number, number, number]; // [w, x, y, z] MuJoCo convention OR Three [x,y,z,w] via quatOrder
  quatOrder?: 'wxyz' | 'xyzw';
  scale?: number;
  center?: boolean;
  castShadow?: boolean;
  receiveShadow?: boolean;
  onLoaded?: (mesh: THREE.Mesh) => void;
}): Promise<THREE.Mesh | null> {
  return loadStlGeometry(params.url, {
    scale: params.scale,
    center: params.center,
    computeNormals: true,
  }).then((geom) => {
    if (!geom) return null;

    const mesh = new THREE.Mesh(geom, params.material);
    mesh.castShadow = params.castShadow ?? true;
    mesh.receiveShadow = params.receiveShadow ?? true;

    if (params.position) {
      mesh.position.set(params.position[0], params.position[1], params.position[2]);
    }
    if (params.rpy) {
      // URDF RPY = intrinsic ZYX (extrinsic XYZ)
      mesh.rotation.set(params.rpy[0], params.rpy[1], params.rpy[2], 'ZYX');
    } else if (params.quaternion) {
      const q = params.quaternion;
      if (params.quatOrder === 'wxyz') {
        mesh.quaternion.set(q[1], q[2], q[3], q[0]).normalize();
      } else {
        mesh.quaternion.set(q[0], q[1], q[2], q[3]).normalize();
      }
    }

    params.parent.add(mesh);
    if (params.fallback) {
      params.fallback.visible = false;
    }
    params.onLoaded?.(mesh);
    return mesh;
  });
}

export const CAD_PATHS = {
  so101: {
    base: '/assets/cad/so101/base_so101_v2.stl',
    baseMotorHolder: '/assets/cad/so101/base_motor_holder_so101_v1.stl',
    wavesharePlate: '/assets/cad/so101/waveshare_mounting_plate_so101_v2.stl',
    sts3215: '/assets/cad/so101/sts3215_03a_v1.stl',
    sts3215NoHorn: '/assets/cad/so101/sts3215_03a_no_horn_v1.stl',
    rotationPitch: '/assets/cad/so101/rotation_pitch_so101_v1.stl',
    motorHolderBase: '/assets/cad/so101/motor_holder_so101_base_v1.stl',
    upperArm: '/assets/cad/so101/upper_arm_so101_v1.stl',
    underArm: '/assets/cad/so101/under_arm_so101_v1.stl',
    motorHolderWrist: '/assets/cad/so101/motor_holder_so101_wrist_v1.stl',
    wristRollPitch: '/assets/cad/so101/wrist_roll_pitch_so101_v2.stl',
    wristCamera: '/assets/cad/so101/wrist_camera_so101_v1.stl',
  },
  amazingHand: {
    soArmInterface: '/assets/cad/amazing_hand/SO-ARM_Interface.stl',
    wristInterface: '/assets/cad/amazing_hand/r_wrist_interface.stl',
    handPlate: '/assets/cad/amazing_hand/r_hand_plate.stl',
    palmShell: '/assets/cad/amazing_hand/R-Palm_Shell.stl',
    topShell: '/assets/cad/amazing_hand/R-Top_Shell.stl',
    fingerFrame1: '/assets/cad/amazing_hand/finger_frame_1.stl',
    fingerFrame2: '/assets/cad/amazing_hand/finger_frame_2.stl',
    proximal: '/assets/cad/amazing_hand/proximal.stl',
    proximalShell: '/assets/cad/amazing_hand/proximal_shell.stl',
    distal: '/assets/cad/amazing_hand/distal.stl',
    distalShell: '/assets/cad/amazing_hand/distal_shell.stl',
    scs0009: '/assets/cad/amazing_hand/scs0009.stl',
    link: '/assets/cad/amazing_hand/link.stl',
    gimbal: '/assets/cad/amazing_hand/gimbal.stl',
    customServoHorn: '/assets/cad/amazing_hand/custom_servo_horn.stl',
  },
} as const;
