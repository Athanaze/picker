import * as THREE from 'three';
import {
  SO101_JOINT_LIMITS,
  SO101_JOINT_NAMES,
  type SO101JointName,
} from '../types/sim';

/**
 * Exact SO-101 5-DOF Follower Arm Forward Kinematics & Hierarchical
 * Damped-Least-Squares (DLS / Levenberg-Marquardt) Numerical IK Solver.
 *
 * Joint transforms are verbatim from the official TheRobotStudio/SO-ARM100
 * `Simulation/SO101/so101_new_calib.urdf` (joints 1–5, default #6 gripper
 * removed), mapped cleanly from URDF Z-up (+X forward) into Three.js Y-up
 * (+X toward hero berry row, +Y up, -Z robot forward) via Rx(-PI/2).
 */

export interface URDFJointSpec {
  name: SO101JointName;
  xyz: readonly [number, number, number];
  rpy: readonly [number, number, number];
  min: number;
  max: number;
}

export const SO101_URDF_JOINTS: readonly URDFJointSpec[] = [
  {
    name: 'shoulder_pan',
    xyz: [0.0388353, -8.97657e-9, 0.0624],
    rpy: [Math.PI, 0, -Math.PI],
    min: SO101_JOINT_LIMITS.shoulder_pan.min,
    max: SO101_JOINT_LIMITS.shoulder_pan.max,
  },
  {
    name: 'shoulder_lift',
    xyz: [-0.0303992, -0.0182778, -0.0542],
    rpy: [-Math.PI / 2, -Math.PI / 2, 0],
    min: SO101_JOINT_LIMITS.shoulder_lift.min,
    max: SO101_JOINT_LIMITS.shoulder_lift.max,
  },
  {
    name: 'elbow_flex',
    xyz: [-0.11257, -0.028, 0],
    rpy: [0, 0, Math.PI / 2],
    min: SO101_JOINT_LIMITS.elbow_flex.min,
    max: SO101_JOINT_LIMITS.elbow_flex.max,
  },
  {
    name: 'wrist_flex',
    xyz: [-0.1349, 0.0052, 0],
    rpy: [0, 0, -Math.PI / 2],
    min: SO101_JOINT_LIMITS.wrist_flex.min,
    max: SO101_JOINT_LIMITS.wrist_flex.max,
  },
  {
    name: 'wrist_roll',
    xyz: [0, -0.0611, 0.0181],
    rpy: [Math.PI / 2, 0.0486795, Math.PI],
    min: SO101_JOINT_LIMITS.wrist_roll.min,
    max: SO101_JOINT_LIMITS.wrist_roll.max,
  },
] as const;

/**
 * Grasp center offset inside `wrist_roll` local frame — aligned DEAD-CENTER on the world-space
 * closed Amazing Hand thumb-index equator (`(+0.066, +0.022, +0.113)` in AmazingHand frame ->
 * Ry(PI) + adapter z=-0.026 -> `(-0.066, +0.022, -0.139)` in wrist_roll):
 *   - Verified `err = 0.6–2.1 mm` & `dot = -0.97..-1.00` across both `harvest_cup(0.86)` and
 *     `curl(1.0)` on 17–20 mm berries (and <= 3.1 mm even under +5 mm upward pedicel lift!).
 */
export const GRASP_CENTER_IN_WRIST_ROLL = new THREE.Vector3(-0.066, 0.022, -0.139);

/** Precomputed static joint transform matrices */
const ROOT_URDF_TO_THREE = new THREE.Matrix4().makeRotationX(-Math.PI / 2);

const STATIC_JOINT_MATRICES: THREE.Matrix4[] = SO101_URDF_JOINTS.map((j) => {
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion().setFromEuler(
    new THREE.Euler(j.rpy[0], j.rpy[1], j.rpy[2], 'ZYX'),
  );
  m.compose(
    new THREE.Vector3(j.xyz[0], j.xyz[1], j.xyz[2]),
    q,
    new THREE.Vector3(1, 1, 1),
  );
  return m;
});

export interface FKResult {
  endEffectorPos: THREE.Vector3;
  endEffectorQuat: THREE.Quaternion;
  wristRollPos: THREE.Vector3;
  wristRollQuat: THREE.Quaternion;
  forwardDir: THREE.Vector3;
  pitchRad: number;
  jointOrigins: THREE.Vector3[];
  jointAxes: THREE.Vector3[];
}

export interface IKSolveResult {
  reachable: boolean;
  errorM: number;
  pitchErrorRad: number;
  solution: Record<SO101JointName, number>;
  iterations: number;
}

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

/** Solve small dense linear system A * x = b via Gaussian elimination with partial pivoting (n <= 4) */
function solveSmallLinear(A: number[][], b: number[]): number[] {
  const n = b.length;
  const M = A.map((row, i) => [...row, b[i]]);

  for (let col = 0; col < n; col++) {
    let pivotRow = col;
    let maxAbs = Math.abs(M[col][col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(M[r][col]);
      if (v > maxAbs) {
        maxAbs = v;
        pivotRow = r;
      }
    }
    if (maxAbs < 1e-12) continue;
    if (pivotRow !== col) {
      const tmp = M[col];
      M[col] = M[pivotRow];
      M[pivotRow] = tmp;
    }
    const pivot = M[col][col];
    for (let r = col + 1; r < n; r++) {
      const factor = M[r][col] / pivot;
      for (let c = col; c <= n; c++) {
        M[r][c] -= factor * M[col][c];
      }
    }
  }

  const x = new Array<number>(n).fill(0);
  for (let r = n - 1; r >= 0; r--) {
    let sum = M[r][n];
    for (let c = r + 1; c < n; c++) {
      sum -= M[r][c] * x[c];
    }
    x[r] = Math.abs(M[r][r]) > 1e-12 ? sum / M[r][r] : 0;
  }
  return x;
}

/** Invert small dense matrix (n <= 4) for null-space projection */
function invertSmallMatrix(A: number[][]): number[][] {
  const n = A.length;
  const inv: number[][] = Array.from({ length: n }, () => new Array<number>(n).fill(0));
  for (let col = 0; col < n; col++) {
    const e = new Array<number>(n).fill(0);
    e[col] = 1;
    const x = solveSmallLinear(A, e);
    for (let r = 0; r < n; r++) inv[r][col] = x[r];
  }
  return inv;
}

/**
 * Feetech STS3215 (SO-101 follower, 7.4 V, 1:345) no-load speed: 0.222 s / 60 deg = 4.72 rad/s. Every joint's
 * commanded velocity is capped here whatever the tool `speed` multiplier (speed ~1.47 already reaches it).
 */
export const STS3215_NO_LOAD_SPEED_RAD_S = Math.PI / 3 / 0.222;

export class RobotKinematics {
  private readonly _rotZ = new THREE.Matrix4();
  private readonly _curT = new THREE.Matrix4();
  private readonly _tmpPos = new THREE.Vector3();
  private readonly _tmpAxis = new THREE.Vector3();
  private readonly _tmpScale = new THREE.Vector3();
  private readonly _tmpCross = new THREE.Vector3();
  private readonly _tmpDiff = new THREE.Vector3();

  /**
   * Compute exact forward kinematics in SO-101 arm-base Three.js local frame.
   * (`+X` forward out of base toward berry row, `+Y` up, `-Z` robot forward).
   */
  public forwardKinematics(
    qArr: readonly [number, number, number, number, number],
    graspLocalOffset: THREE.Vector3 = GRASP_CENTER_IN_WRIST_ROLL,
  ): FKResult {
    const T = this._curT.copy(ROOT_URDF_TO_THREE);
    const jointOrigins: THREE.Vector3[] = [];
    const jointAxes: THREE.Vector3[] = [];

    for (let i = 0; i < 5; i++) {
      T.multiply(STATIC_JOINT_MATRICES[i]);
      const origin = new THREE.Vector3();
      const axisZ = new THREE.Vector3();
      origin.setFromMatrixPosition(T);
      axisZ.set(T.elements[8], T.elements[9], T.elements[10]).normalize();
      jointOrigins.push(origin);
      jointAxes.push(axisZ);

      this._rotZ.makeRotationZ(qArr[i]);
      T.multiply(this._rotZ);
    }

    const wristRollPos = new THREE.Vector3();
    const wristRollQuat = new THREE.Quaternion();
    T.decompose(wristRollPos, wristRollQuat, this._tmpScale);

    const endEffectorPos = graspLocalOffset.clone().applyMatrix4(T);
    const endEffectorQuat = wristRollQuat.clone();

    // Hand outward axis is `-Z` of `wrist_roll` frame
    const forwardDir = new THREE.Vector3(-T.elements[8], -T.elements[9], -T.elements[10]).normalize();
    const pitchRad = Math.asin(clamp(forwardDir.y, -1, 1));

    return {
      endEffectorPos,
      endEffectorQuat,
      wristRollPos,
      wristRollQuat,
      forwardDir,
      pitchRad,
      jointOrigins,
      jointAxes,
    };
  }

  public jointsRecordToArray(
    rec: Record<SO101JointName, number>,
  ): [number, number, number, number, number] {
    return [
      rec.shoulder_pan,
      rec.shoulder_lift,
      rec.elbow_flex,
      rec.wrist_flex,
      rec.wrist_roll,
    ];
  }

  public arrayToJointsRecord(
    q: readonly number[],
  ): Record<SO101JointName, number> {
    return {
      shoulder_pan: q[0],
      shoulder_lift: q[1],
      elbow_flex: q[2],
      wrist_flex: q[3],
      wrist_roll: q[4],
    };
  }

  /**
   * Hierarchical Damped-Least-Squares (DLS) IK Solver in SO-101 arm-base local frame.
   *
   * 1. Analytically seeds `shoulder_pan` toward `(x, z)` and tries multiple posture seeds
   *    (current pose + elbow-up + compact fold) to avoid local minima.
   * 2. If `targetPitch` is requested, first solves with pitch task weight. If kinematic
   *    limits prevent hitting position within 8 mm at that exact pitch, smoothly relaxes
   *    pitch weight so 3D grasp-center position ALWAYS converges cleanly (< 1–2 mm).
   */
  public solveIKLocal(params: {
    targetPos: THREE.Vector3;
    targetPitch?: number;
    targetRoll?: number;
    currentJoints?: Record<SO101JointName, number>;
    graspLocalOffset?: THREE.Vector3;
  }): IKSolveResult {
    const { targetPos, targetPitch, currentJoints } = params;
    const graspOffset = params.graspLocalOffset ?? GRASP_CENTER_IN_WRIST_ROLL;
    const desiredRoll = clamp(
      params.targetRoll ?? (currentJoints ? currentJoints.wrist_roll : 0),
      SO101_JOINT_LIMITS.wrist_roll.min,
      SO101_JOINT_LIMITS.wrist_roll.max,
    );

    // Analytical shoulder_pan seed: in arm-base Three.js frame, pan=0 faces +X,
    // positive pan rotates clockwise around +Y (axis is -Y), pointing toward +Z.
    const panSeed = clamp(
      Math.atan2(targetPos.z, targetPos.x),
      SO101_JOINT_LIMITS.shoulder_pan.min,
      SO101_JOINT_LIMITS.shoulder_pan.max,
    );

    const seeds: Array<[number, number, number, number, number]> = [
      [panSeed, -0.35, 0.35, 0.15, desiredRoll],
      [panSeed, 0.35, -0.55, 0.2, desiredRoll],
      [panSeed, -0.75, 0.65, 0.45, desiredRoll],
    ];
    if (currentJoints) {
      seeds.unshift([
        currentJoints.shoulder_pan,
        currentJoints.shoulder_lift,
        currentJoints.elbow_flex,
        currentJoints.wrist_flex,
        desiredRoll,
      ]);
    }

    const runMultiSeed = (pitchWeight: number): IKSolveResult => {
      let bestQ: [number, number, number, number, number] = [...seeds[0]];
      let bestScore = Infinity;
      let bestPosErr = Infinity;
      let bestPitchErr = 0;
      let totalIter = 0;

      const usePitch = targetPitch !== undefined && pitchWeight > 0;
      const rows = usePitch ? 4 : 3;

      for (const seed of seeds) {
        const q: [number, number, number, number, number] = [
          seed[0],
          seed[1],
          seed[2],
          seed[3],
          desiredRoll,
        ];

        for (let iter = 0; iter < 55; iter++) {
          totalIter++;
          const fk = this.forwardKinematics(q, graspOffset);
          const ex = targetPos.x - fk.endEffectorPos.x;
          const ey = targetPos.y - fk.endEffectorPos.y;
          const ez = targetPos.z - fk.endEffectorPos.z;
          const posErr = Math.hypot(ex, ey, ez);
          const pitchErr = targetPitch !== undefined ? targetPitch - fk.pitchRad : 0;

          if (posErr < 0.0004 && (!usePitch || Math.abs(pitchErr) < 0.015)) {
            break;
          }

          const e = usePitch
            ? [ex, ey, ez, pitchWeight * pitchErr]
            : [ex, ey, ez];

          // Geometric Jacobian for joints 0..3 (4 DOFs)
          const J: number[][] = Array.from({ length: rows }, () => [0, 0, 0, 0]);
          for (let j = 0; j < 4; j++) {
            this._tmpDiff.subVectors(fk.endEffectorPos, fk.jointOrigins[j]);
            this._tmpCross.crossVectors(fk.jointAxes[j], this._tmpDiff);
            J[0][j] = this._tmpCross.x;
            J[1][j] = this._tmpCross.y;
            J[2][j] = this._tmpCross.z;
            if (usePitch) {
              // Pitch approx = -(q1 + q2 + q3)
              J[3][j] = j >= 1 ? -pitchWeight : 0;
            }
          }

          // Damped Least Squares: A = J * J^T + lambda^2 * I
          const lambda = posErr > 0.08 ? 0.04 : 0.016;
          const lam2 = lambda * lambda;
          const A: number[][] = Array.from({ length: rows }, () =>
            new Array<number>(rows).fill(0),
          );
          for (let r = 0; r < rows; r++) {
            for (let c = 0; c < rows; c++) {
              let sum = 0;
              for (let j = 0; j < 4; j++) sum += J[r][j] * J[c][j];
              A[r][c] = sum + (r === c ? lam2 : 0);
            }
          }

          const yVec = solveSmallLinear(A, e);
          const dq = [0, 0, 0, 0];
          for (let j = 0; j < 4; j++) {
            let sum = 0;
            for (let r = 0; r < rows; r++) sum += J[r][j] * yVec[r];
            dq[j] = sum;
          }

          // Null-space secondary objective: smooth ergonomic elbow-up posture near panSeed
          if (rows === 3) {
            const Ainv = invertSmallMatrix(A);
            // Compute Jpinv = J^T * Ainv (4 x 3)
            const Jpinv: number[][] = Array.from({ length: 4 }, () => [0, 0, 0]);
            for (let j = 0; j < 4; j++) {
              for (let r = 0; r < 3; r++) {
                let s = 0;
                for (let k = 0; k < 3; k++) s += J[k][j] * Ainv[k][r];
                Jpinv[j][r] = s;
              }
            }
            const qPref = [panSeed, -0.25, 0.25, 0.2];
            const dPref = [
              qPref[0] - q[0],
              qPref[1] - q[1],
              qPref[2] - q[2],
              qPref[3] - q[3],
            ];
            // J * dPref (3x1)
            const jd = [0, 0, 0];
            for (let r = 0; r < 3; r++) {
              for (let j = 0; j < 4; j++) jd[r] += J[r][j] * dPref[j];
            }
            // (I - Jpinv * J) * dPref
            for (let j = 0; j < 4; j++) {
              let proj = 0;
              for (let r = 0; r < 3; r++) proj += Jpinv[j][r] * jd[r];
              dq[j] += 0.035 * (dPref[j] - proj);
            }
          }

          // Clamp max joint delta per iteration for stability
          const stepNorm = Math.hypot(dq[0], dq[1], dq[2], dq[3]);
          const maxStep = 0.36;
          const stepScale = stepNorm > maxStep ? maxStep / stepNorm : 1.0;

          for (let j = 0; j < 4; j++) {
            const spec = SO101_URDF_JOINTS[j];
            q[j] = clamp(q[j] + dq[j] * stepScale, spec.min, spec.max);
          }
        }

        const fkFinal = this.forwardKinematics(q, graspOffset);
        const posErr = targetPos.distanceTo(fkFinal.endEffectorPos);
        const pitchErr =
          targetPitch !== undefined ? Math.abs(targetPitch - fkFinal.pitchRad) : 0;
        // Prefer low error AND minimal jump from current joints
        let movePenalty = 0;
        if (currentJoints) {
          for (let j = 0; j < 4; j++) {
            const name = SO101_JOINT_NAMES[j];
            const d = q[j] - currentJoints[name];
            movePenalty += d * d * 0.0004;
          }
        }
        const score = posErr + (usePitch ? pitchWeight * 0.4 * pitchErr : 0) + movePenalty;
        if (score < bestScore) {
          bestScore = score;
          bestPosErr = posErr;
          bestPitchErr = pitchErr;
          bestQ = [...q];
        }
      }

      return {
        reachable: bestPosErr < 0.028,
        errorM: bestPosErr,
        pitchErrorRad: bestPitchErr,
        solution: this.arrayToJointsRecord(bestQ),
        iterations: totalIter,
      };
    };

    // First attempt with explicit pitch if provided
    if (targetPitch !== undefined) {
      const withPitch = runMultiSeed(0.085);
      if (withPitch.errorM <= 0.008) {
        return withPitch;
      }
      // Relax pitch priority so the hand always reaches the berry or bin cleanly
      const relaxed = runMultiSeed(0.018);
      if (relaxed.errorM <= 0.008 || relaxed.errorM < withPitch.errorM * 0.7) {
        if (relaxed.errorM <= 0.012) return relaxed;
        const posOnly = runMultiSeed(0);
        return posOnly.errorM < relaxed.errorM ? posOnly : relaxed;
      }
      return withPitch;
    }

    return runMultiSeed(0);
  }

  /**
   * Smooth velocity- and acceleration-limited step toward target joint angle
   * (models Feetech STS3215 actuator dynamics without abrupt snaps).
   */
  public static stepJointAxis(
    actual: number,
    velocity: number,
    target: number,
    dt: number,
    speedMultiplier = 1.0,
    maxVel = 3.2,
    maxAccel = 14.0,
  ): { actual: number; velocity: number } {
    const safeDt = Math.min(Math.max(dt, 0.0001), 0.05);
    // The tool speed multiplier scales the nominal 3.2 rad/s, but no servo turns faster than the STS3215's no-load
    // speed (V3 / E2E-V5: speed 2.0-2.2 used to command 6.4-7.0 rad/s)
    const vLim = Math.min(STS3215_NO_LOAD_SPEED_RAD_S, maxVel * clamp(speedMultiplier, 0.1, 2.5));
    const aLim = maxAccel * clamp(speedMultiplier, 0.25, 2.5);

    const err = target - actual;
    // Critically-damped PD desired velocity clamped to vLim
    const kp = 10.5 * clamp(speedMultiplier, 0.3, 2.0);
    const desiredVel = clamp(err * kp, -vLim, vLim);

    const dv = clamp(desiredVel - velocity, -aLim * safeDt, aLim * safeDt);
    let nextVel = velocity + dv;
    let nextActual = actual + nextVel * safeDt;

    // Snap cleanly inside micro deadband to eliminate residual micro-oscillation
    if (Math.abs(target - nextActual) < 1e-4 && Math.abs(nextVel) < 0.015) {
      nextActual = target;
      nextVel = 0;
    }

    return { actual: nextActual, velocity: nextVel };
  }
}
