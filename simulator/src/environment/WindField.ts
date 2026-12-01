import * as THREE from 'three';
import type { IWindField } from '../types/sim';

export interface WindFieldConfig {
  /** Base mean wind speed in m/s at reference 1.0m canopy height */
  speedMs: number;
  /** Turbulence and gust amplitude factor [0..1] */
  gustiness: number;
  /** Prevailing horizontal wind direction in radians (0 = +X, PI/2 = +Z) */
  directionRad: number;
}

/** Fast deterministic 3D lattice hash returning [-1, 1] */
function hash3(ix: number, iy: number, iz: number, seed: number): number {
  let h =
    Math.imul(ix, 374761393) +
    Math.imul(iy, 668265263) +
    Math.imul(iz, 2147483647) +
    Math.imul(seed, 1442695041);
  h = (h ^ (h >>> 13)) >>> 0;
  h = Math.imul(h, 1274126177) >>> 0;
  return ((h ^ (h >>> 16)) >>> 0) / 2147483648 - 1.0;
}

function smoothstep(t: number): number {
  return t * t * (3 - 2 * t);
}

/** Smooth deterministic 3D value noise in [-1, 1] */
function valueNoise3D(x: number, y: number, z: number, seed: number): number {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const iz = Math.floor(z);

  const fx = smoothstep(x - ix);
  const fy = smoothstep(y - iy);
  const fz = smoothstep(z - iz);

  const c000 = hash3(ix, iy, iz, seed);
  const c100 = hash3(ix + 1, iy, iz, seed);
  const c010 = hash3(ix, iy + 1, iz, seed);
  const c110 = hash3(ix + 1, iy + 1, iz, seed);
  const c001 = hash3(ix, iy, iz + 1, seed);
  const c101 = hash3(ix + 1, iy, iz + 1, seed);
  const c011 = hash3(ix, iy + 1, iz + 1, seed);
  const c111 = hash3(ix + 1, iy + 1, iz + 1, seed);

  const x00 = c000 + (c100 - c000) * fx;
  const x10 = c010 + (c110 - c010) * fx;
  const x01 = c001 + (c101 - c001) * fx;
  const x11 = c011 + (c111 - c011) * fx;

  const y0 = x00 + (x10 - x00) * fy;
  const y1 = x01 + (x11 - x01) * fy;

  return y0 + (y1 - y0) * fz;
}

/**
 * Deterministic multi-octave 3D spatial-temporal wind gust field.
 * Models atmospheric boundary-layer vertical shear, rolling downwind gust fronts,
 * medium canopy-scale swirling eddies, and fine high-frequency leaf flutter.
 */
export class WindField implements IWindField {
  private speedMs: number;
  private gustiness: number;
  private directionRad: number;
  private dirX: number;
  private dirZ: number;
  private perpX: number;
  private perpZ: number;

  constructor(config?: Partial<WindFieldConfig>) {
    this.speedMs = config?.speedMs ?? 0.45;
    this.gustiness = config?.gustiness ?? 0.12;
    this.directionRad = config?.directionRad ?? 0.42; // Diagonal across/along berry rows
    this.dirX = Math.cos(this.directionRad);
    this.dirZ = Math.sin(this.directionRad);
    this.perpX = -this.dirZ;
    this.perpZ = this.dirX;
  }

  public setParams(windSpeedMs: number, gustiness: number, directionDeg?: number): void {
    const rad = directionDeg !== undefined ? THREE.MathUtils.degToRad(directionDeg) : undefined;
    this.setWind(windSpeedMs, gustiness, rad);
  }

  public setWind(speedMs: number, gustiness: number, directionRad?: number): void {
    this.speedMs = Math.max(0, speedMs);
    this.gustiness = Math.max(0, Math.min(1.5, gustiness));
    if (directionRad !== undefined) {
      this.directionRad = directionRad;
      this.dirX = Math.cos(directionRad);
      this.dirZ = Math.sin(directionRad);
      this.perpX = -this.dirZ;
      this.perpZ = this.dirX;
    }
  }

  public updateFromWeather(weather: { windSpeedMs: number; windGustiness: number }): void {
    this.setWind(weather.windSpeedMs, weather.windGustiness);
  }

  public getSpeedMs(): number {
    return this.speedMs;
  }

  public getGustiness(): number {
    return this.gustiness;
  }

  public getDirectionRad(): number {
    return this.directionRad;
  }

  /** Returns the steady mean horizontal wind vector (m/s) */
  public getMeanWindVector(out = new THREE.Vector3()): THREE.Vector3 {
    return out.set(this.dirX * this.speedMs, 0, this.dirZ * this.speedMs);
  }

  /**
   * Sample smooth 3D turbulent wind velocity vector (m/s) at world position (x, y, z) and timeSec.
   * Calm natural scaling: strictly zero at windSpeedMs === 0, gentle breathing in calm daylight,
   * moderate breeze in light rain, and rolling gusts in gusty_wind.
   * Safe for high-frequency per-cane / per-leaf calls; pass optional `out` to avoid allocations.
   */
  public sampleWind(
    x: number,
    y: number,
    z: number,
    timeSec: number,
    out = new THREE.Vector3(),
  ): THREE.Vector3 {
    const baseSpeed = this.speedMs;
    // Strictly 100% still whenever mean wind speed is zero (regardless of gustiness slider!)
    if (baseSpeed <= 0.001) {
      return out.set(0, 0, 0);
    }

    // 1. Atmospheric boundary-layer vertical shear profile (calm near soil, stronger at upper canes)
    const heightClamped = Math.max(0.05, y + 0.08);
    const heightProfile = Math.pow(heightClamped, 0.30);

    // 2. Rolling mesoscale gust fronts propagating smoothly downwind across the berry row
    const alongWind = x * this.dirX + z * this.dirZ;
    const crossWind = x * this.perpX + z * this.perpZ;
    const advectSpeed = Math.max(0.65, baseSpeed * 0.55);
    const gustPhase = alongWind * 0.26 - timeSec * advectSpeed * 0.38;

    const slowEnvelope = valueNoise3D(
      alongWind * 0.14 - timeSec * 0.18,
      crossWind * 0.16,
      timeSec * 0.14,
      17,
    );
    const rollingWave =
      0.55 * Math.sin(gustPhase + slowEnvelope * 1.8) +
      0.30 * Math.sin(gustPhase * 1.85 + 1.4 - timeSec * 0.28) +
      0.15 * slowEnvelope;

    // Toned-down (~0.35x) proportional gust bursts strictly scaled by baseSpeed
    const gustBoost = Math.max(-0.32, rollingWave) * this.gustiness * baseSpeed * 0.32;

    // 3. Gentle canopy-scale swirling eddies (lateral sway + mild vertical lift)
    const eddyX = x * 0.50 - this.dirX * timeSec * advectSpeed * 0.28;
    const eddyY = y * 0.60 + timeSec * 0.22;
    const eddyZ = z * 0.50 - this.dirZ * timeSec * advectSpeed * 0.28;

    const eddyAlong = valueNoise3D(eddyX, eddyY, eddyZ, 41);
    const eddyCross = valueNoise3D(eddyX + 19.3, eddyY + 7.1, eddyZ - 11.7, 73);
    const eddyVert = valueNoise3D(eddyX - 13.4, eddyY + 23.8, eddyZ + 5.2, 109);

    const eddyScale = baseSpeed * (0.08 + this.gustiness * 0.18);

    // 4. Fine organic leaf & pedicel flutter strictly scaled by baseSpeed
    const flutterT = timeSec * (2.6 + baseSpeed * 0.45);
    const flutterAmp = baseSpeed * (0.025 + this.gustiness * 0.045);
    const flutterAlong = Math.sin(flutterT + x * 4.7 + y * 5.3 + z * 4.1) * flutterAmp;
    const flutterCross = Math.cos(flutterT * 1.27 + x * 5.9 - z * 5.1 + y * 3.7) * flutterAmp;
    const flutterVert = Math.sin(flutterT * 1.53 + z * 6.3 + x * 3.8) * flutterAmp * 0.55;

    // Calm ~0.48x effective velocity envelope for realistic organic cane & foliage deflection
    const alongMag = (baseSpeed * 0.48 + gustBoost + eddyAlong * eddyScale + flutterAlong) * heightProfile;
    const crossMag = (eddyCross * eddyScale * 0.65 + flutterCross) * heightProfile;
    const vertMag = (eddyVert * eddyScale * 0.28 + flutterVert) * heightProfile;

    return out.set(
      this.dirX * alongMag + this.perpX * crossMag,
      vertMag,
      this.dirZ * alongMag + this.perpZ * crossMag,
    );
  }

  /** Lightweight scalar gust intensity [0..1+] for instanced foliage/grass animation */
  public sampleGustFactor(x: number, z: number, timeSec: number): number {
    if (this.speedMs <= 0.001) return 0;
    const along = x * this.dirX + z * this.dirZ;
    const phase = along * 0.26 - timeSec * Math.max(0.65, this.speedMs * 0.55) * 0.38;
    const n = valueNoise3D(along * 0.14 - timeSec * 0.18, 0.5, z * 0.16, 17);
    const wave = 0.5 + 0.5 * Math.sin(phase + n * 1.8);
    return (this.speedMs / 7.5) * (0.45 + wave * (0.45 + this.gustiness * 0.75));
  }
}
