import * as THREE from 'three';
import {
  WEATHER_PRESETS,
  type IEnvironmentModule,
  type IPhysicsWorld,
  type SolidCollisionPrimitive,
  type WeatherConfig,
} from '../types/sim';
import {
  createEnvironmentTextures,
  type EnvironmentTextureBundle,
  type PBRTextureSet,
} from './EnvironmentTextures';
import { FarmEnvironment } from './FarmEnvironment';
import { SkyWeatherSystem } from './SkyWeatherSystem';
import { WindField, type WindFieldConfig } from './WindField';

export {
  createEnvironmentTextures,
  FarmEnvironment,
  SkyWeatherSystem,
  WindField,
};
export type { EnvironmentTextureBundle, PBRTextureSet, WindFieldConfig };

/**
 * Integrated Environment, Terrain, Trellis, Dynamic Sky, Lighting, Weather & 3D Wind Field Module.
 * Implements `IEnvironmentModule` from `src/types/sim.ts`.
 */
export class EnvironmentModule implements IEnvironmentModule {
  public readonly group = new THREE.Group();
  public readonly windField: WindField;
  public readonly textures: EnvironmentTextureBundle;
  public readonly farm: FarmEnvironment;
  public readonly skyWeather: SkyWeatherSystem;

  private readonly wetnessListeners = new Set<(wetness: number) => void>();

  constructor(physics?: IPhysicsWorld | null, initialWeather?: Partial<WeatherConfig>) {
    this.group.name = 'EnvironmentModule';

    const resolvedInitial: WeatherConfig = {
      ...WEATHER_PRESETS[initialWeather?.preset ?? 'golden_hour'],
      ...initialWeather,
    };

    this.textures = createEnvironmentTextures();
    this.windField = new WindField({
      speedMs: resolvedInitial.windSpeedMs,
      gustiness: resolvedInitial.windGustiness,
      directionRad: 0.42,
    });

    this.farm = new FarmEnvironment(this.textures, physics);
    this.skyWeather = new SkyWeatherSystem(resolvedInitial, {
      onWetnessChange: (wetness) => {
        this.farm.setWetness(wetness);
        for (const fn of this.wetnessListeners) {
          fn(wetness);
        }
      },
    });

    // Sync initial farm wetness immediately
    this.farm.setWetness(this.skyWeather.getWetness());

    this.group.add(this.skyWeather.group);
    this.group.add(this.farm.group);
  }

  public get sunLight(): THREE.DirectionalLight {
    return this.skyWeather.sunLight;
  }

  public setWeather(config: Partial<WeatherConfig>): void {
    this.skyWeather.setWeather(config);
    const updated = this.skyWeather.getWeather();
    this.windField.updateFromWeather(updated);
  }

  public getWeather(): WeatherConfig {
    return this.skyWeather.getWeather();
  }

  public getWetness(): number {
    return this.skyWeather.getWetness();
  }

  /** Normalized outdoor daylight scale [0.06 dusk .. 1.0 bright sun] for dynamic plant/material lighting */
  public getAmbientLightScale(): number {
    return this.skyWeather.getAmbientLightScale();
  }

  /** Scale flanking commercial berry hedgerow & background berry cluster fullness (0.5 Sparse .. 2.5 Jungle) */
  public setPlantationDensity(density: number): void {
    this.farm.setPlantationDensity(density);
  }

  public getPlantationDensity(): number {
    return this.farm.getPlantationDensity();
  }

  /** Precomputed zero-alloc rigid ground/raised-bed/trellis-post/steel-guide-wire primitives & non-rigid plant-side wire proxies */
  public getSolidColliders(): SolidCollisionPrimitive[] {
    return this.farm.getSolidColliders();
  }

  /** Toggle Orchard Rapier3D terrain, raised-bed, and trellis-post colliders (disabled in Focus Lab mode) */
  public setPhysicsEnabled(enabled: boolean): void {
    this.farm.setPhysicsEnabled(enabled);
  }

  /** Optional hook for plants/robot/engine to receive glossy wet-material callbacks */
  public onWetnessChange(listener: (wetness: number) => void): () => void {
    this.wetnessListeners.add(listener);
    listener(this.getWetness());
    return () => {
      this.wetnessListeners.delete(listener);
    };
  }

  /** Optional hook to keep tight shadow frustum centered near robot as it drives down the row */
  public setShadowFocusPoint(x: number, y: number, z: number): void {
    this.skyWeather.setFocusPoint(x, y, z);
  }

  public update(
    dt: number,
    elapsedSec: number,
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
  ): void {
    this.skyWeather.update(dt, elapsedSec, renderer, scene, this.windField);
    this.farm.update(dt, elapsedSec, this.windField);
  }

  public dispose(): void {
    this.wetnessListeners.clear();
    this.skyWeather.dispose();
    this.farm.dispose();
    this.textures.dispose();
  }
}

export function createEnvironmentModule(
  physics?: IPhysicsWorld | null,
  initialWeather?: Partial<WeatherConfig>,
): EnvironmentModule {
  return new EnvironmentModule(physics, initialWeather);
}
