import type { IPhysicsWorld, IPlantSystemModule, PlantPhysicsConfig } from '../types/sim';
import { BerryRowBuilder } from './BerryRowBuilder';

export { createRng, getPlantTextures, type PlantTextureSet } from './FoliageTextures';
export {
  ElasticCaneChain,
  evalSphereVsCapsule,
  evalSphereVsOBB,
  evalSphereVsSolid,
  computeSolidBounds,
  type CaneChainConfig,
  type ObstacleSphere,
  type SolidHitResult,
} from './CanePhysics';
export {
  RaspberryFruit,
  disposeSharedFruitAssets,
  type RaspberryFruitOptions,
  type SoftBodyPinchResult,
} from './RaspberryFruit';
export {
  RaspberryPlant,
  getSharedPlantAssets,
  setSharedPlantWetness,
  disposeSharedPlantAssets,
  type HeroPlantOptions,
  type PlantVisualCounts,
} from './RaspberryPlant';
export { BerryRowBuilder } from './BerryRowBuilder';

/**
 * Factory creating the complete procedural botanical + flexing cane physics plant system.
 */
export function createPlantSystemModule(
  physicsWorld: IPhysicsWorld,
  initialConfig?: Partial<PlantPhysicsConfig>,
): IPlantSystemModule {
  return new BerryRowBuilder(physicsWorld, initialConfig);
}
