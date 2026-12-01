import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { PhysicsWorld } from './PhysicsWorld';
import { PostFXPipeline } from './PostFXPipeline';
import { FocusLabScene } from './FocusLabScene';
import { executeFocusScenario } from './FocusScenarios';
import { TraceRecorder, type KeyframeSampleSource } from './TraceRecorder';
import { TraceReplayer } from './TraceReplayer';
import { FramePacer, resolveFramePacerConfig, type FramePacerStats } from './FramePacer';
import { BaseMotionGuard } from '../platform/BaseMotionGuard';
import {
  DEFAULT_OPTICAL_PARAMS,
  DEFAULT_PLANT_PHYSICS_CONFIG,
  DEFAULT_POST_FX_CONFIG,
  FINGER_NAMES,
  OPTICAL_CAMERA_IDS,
  clampOpticalRequest,
  PLANTATION_PRESETS,
  SCENE_LAYOUT,
  SO101_JOINT_LIMITS,
  SO101_JOINT_NAMES,
  WEATHER_PRESETS,
  type AmazingHandState,
  type BaseCollisionState,
  type BerryInfo,
  type CameraCaptureResult,
  type FingerContactFeedback,
  type FingerName,
  type FocusScenarioId,
  type GraspPreset,
  type HandFingerTargets,
  type HarnessStatus,
  type HarnessTraceEntry,
  type HarvestStats,
  type IEnvironmentModule,
  type IKTarget,
  type IMobilePlatformModule,
  type IOpticalCameraRig,
  type IPlantSystemModule,
  type IRobotAssemblyModule,
  type MobileBaseState,
  type OpticalCameraId,
  type OpticalParams,
  type OpticalParamAdjustment,
  type PlantPenetrationStats,
  type PlantPhysicsConfig,
  type PlantReplaySnapshot,
  type PlantationPreset,
  type PlatformMode,
  type PlatformSpecs,
  type PostFXConfig,
  type RecordedTrace,
  type ReplayState,
  type RigidCollisionState,
  type RigidPenetrationProbe,
  type RobotProprioception,
  type SO101JointName,
  type SO101JointState,
  type SO101JointTargets,
  type SceneMode,
  type SimCommand,
  type SimController,
  type SimSnapshot,
  type SolidCollisionPrimitive,
  type TraceKeyframe,
  type Vec3Tuple,
  type VelocityCommand,
  type ViewportCameraPose,
  type ViewportCameraPreset,
  type WeatherConfig,
  type WeatherPreset,
  type WorldPose,
  type WristOpticalBasis,
} from '../types/sim';

export interface SimEngineModules {
  environment?: IEnvironmentModule;
  platform?: IMobilePlatformModule;
  robot?: IRobotAssemblyModule;
  plants?: IPlantSystemModule;
  cameras?: IOpticalCameraRig;
}

const VIEWPORT_PRESETS: Record<ViewportCameraPreset, ViewportCameraPose> = {
  hero: {
    position: [-0.94, 0.70, 1.06],
    target: [0.22, 0.58, -0.10],
  },
  arm_closeup: {
    position: [-0.22, 0.72, 0.36],
    target: [0.16, 0.56, -0.08],
  },
  berry_closeup: {
    position: [0.06, 0.64, 0.14],
    target: [0.37, 0.60, -0.11],
  },
  bin_view: {
    position: [-0.36, 0.78, 0.46],
    target: [0.0, 0.44, 0.14],
  },
  behind_robot: {
    position: [0.05, 0.90, 1.16],
    target: [0.24, 0.52, -0.45],
  },
  overhead: {
    position: [-0.22, 1.95, 0.45],
    target: [0.22, 0.42, -0.15],
  },
  focus_lab: {
    position: [-0.26, 0.72, 0.64],
    target: [0.21, 0.56, -0.02],
  },
  focus_macro: {
    position: [0.06, 0.62, 0.24],
    target: [0.33, 0.58, -0.04],
  },
  focus_overhead: {
    position: [0.16, 1.18, 0.14],
    target: [0.30, 0.56, -0.02],
  },
};

const FALLBACK_PLATFORM_SPECS: Record<PlatformMode, PlatformSpecs> = {
  quadruped: {
    id: 'quadruped',
    name: 'AgriPup-Q12 Quadruped',
    tagline: 'Compact open-source QDD 12-DOF legged berry carrier',
    estimatedCostUsd: '$850 – $1,150 DIY',
    payloadKg: 4.0,
    massKg: 6.2,
    footprintM: [0.52, 0.30, 0.36],
    pros: ['Steps over mud, irrigation lines & mulch mounds', 'Adjustable body height/pitch extends arm reach', 'Omnidirectional strafe in narrow rows'],
    cons: ['Higher mechanical complexity than 4WD rover', 'Shorter battery endurance (~45–60 min)'],
  },
  rover: {
    id: 'rover',
    name: 'LeRover-4WD Mini',
    tagline: 'Ultra-low-cost knobby-tire agricultural rover',
    estimatedCostUsd: '$280 – $420 DIY',
    payloadKg: 8.0,
    massKg: 5.5,
    footprintM: [0.54, 0.34, 0.30],
    pros: ['~3x cheaper than QDD quadrupeds', 'Higher payload & 2–3 hr battery life', 'Simple maintenance'],
    cons: ['Fixed deck height (cannot crouch/lean)', 'Skid-steer can disturb loose mulch'],
  },
};

function makeEmptyArmState(): SO101JointState {
  const joints = {} as SO101JointState['joints'];
  for (const name of SO101_JOINT_NAMES) {
    joints[name] = {
      name,
      target: 0,
      actual: 0,
      velocity: 0,
      load: 0,
      min: SO101_JOINT_LIMITS[name].min,
      max: SO101_JOINT_LIMITS[name].max,
    };
  }
  return {
    joints,
    endEffectorPos: [0, 0.65, -0.1],
    endEffectorQuat: [0, 0, 0, 1],
    ikTarget: null,
    ikReachable: true,
    ikErrorM: 0,
    wristLedOn: false,
    cadLoaded: false,
  };
}

function makeEmptyHandState(): AmazingHandState {
  const fingers = {} as AmazingHandState['fingers'];
  for (const name of FINGER_NAMES) {
    fingers[name] = {
      name,
      flex: 0.15,
      abduct: 0,
      targetFlex: 0.15,
      targetAbduct: 0,
      servoLoads: [0.05, 0.05],
      compliance: 0.7,
      contactForceN: 0,
      tipWorldPos: [0, 0.65, -0.1],
    };
  }
  return {
    fingers,
    preset: 'open',
    compliance: 0.7,
    graspCenterWorldPos: [0, 0.65, -0.1],
    heldBerryId: null,
    totalContactForceN: 0,
    gripSqueezeForceN: 0,
  };
}

function makeEmptyBaseState(mode: PlatformMode = 'quadruped'): MobileBaseState {
  return {
    mode,
    position: [...SCENE_LAYOUT.robotStartPos],
    yaw: SCENE_LAYOUT.robotStartYaw,
    bodyHeight: SCENE_LAYOUT.defaultBodyHeight,
    bodyPitch: 0,
    bodyRoll: 0,
    velCmd: { vx: 0, vy: 0, yawRate: 0 },
    gaitPhase: 0,
    isMoving: false,
    specs: FALLBACK_PLATFORM_SPECS[mode],
  };
}

/** Shared empty prim list (no static berry keep-out in the Focus Lab) */
const NO_PRIMS: readonly SolidCollisionPrimitive[] = [];
/** Scratch for the IK tool point in `isArmSettled` (module-level: zero allocation) */
const _ikToolWorldScratch = new THREE.Vector3();

/**
 * Contact back-off (`moveArmDeltaContactAware`, the base engine's): a relative arm move longer than BACKOFF_MIN_LINE_M
 * that STARTS in rigid contact follows a straight Cartesian line out of it in CONTACT_LINE_WAYPOINT_M waypoints
 */
const BACKOFF_MIN_LINE_M = 0.02;
const CONTACT_LINE_WAYPOINT_M = 0.015;

export class SimEngine implements SimController {
  public readonly container: HTMLElement;
  public readonly renderer: THREE.WebGLRenderer;
  public readonly scene: THREE.Scene;
  public readonly mainCamera: THREE.PerspectiveCamera;
  public readonly controls: OrbitControls;
  public readonly physics: PhysicsWorld;
  public readonly postFx: PostFXPipeline;
  private readonly focusLab: FocusLabScene;
  private readonly traceRecorder = new TraceRecorder();
  private readonly traceReplayer = new TraceReplayer();
  private sceneMode: SceneMode = 'orchard';
  private initialSceneMode: SceneMode = 'orchard';
  private physicsDebug = false;
  private focusScenarioRunning: FocusScenarioId | null = null;
  private focusScenarioRunId = 0;
  private savedOrchardPostFxEnabled: boolean | null = null;
  private savedOrchardPlantConfig: PlantPhysicsConfig | null = null;
  private lastFingerFeedback: FingerContactFeedback | null = null;
  private replayHarvestStats: HarvestStats | null = null;
  private replaySimTimeSec = 0;
  private savedLiveSession: {
    weather: WeatherConfig;
    platformMode: PlatformMode;
    plantConfig: PlantPhysicsConfig;
  } | null = null;
  private lastCommandedPitch = 0.04;
  private lastCommandedRoll = 0.0;
  private lastCommandedTargetRobotLocal: THREE.Vector3 | null = null;
  private sseReconnectTimer: ReturnType<typeof setTimeout> | null = null;

  private environment: IEnvironmentModule | null = null;
  private platform: IMobilePlatformModule | null = null;
  private robot: IRobotAssemblyModule | null = null;
  private plants: IPlantSystemModule | null = null;
  private cameras: IOpticalCameraRig | null = null;

  private fallbackLights: THREE.Group | null = null;
  private fallbackGround: THREE.Mesh | null = null;

  private rafId: number | null = null;
  /** Fixed-step physics + capped render cadence of the rAF loop (URL `pacing` / `physicsHz` / `mainViewHz` / `uiHz`) */
  private readonly framePacer = new FramePacer(
    resolveFramePacerConfig(typeof window !== 'undefined' ? window.location.search : ''),
  );
  private simTimeSec = 0;
  private fps = 60;
  private readonly frameTimestamps: number[] = [];
  private smoothedFocusDist = 1.64;
  private paused = false;
  /**
   * Capture clock (tests / true-1.00x videos): while on, the rAF loop advances no physics from wall time and does not
   * render the main view; captureStep() steps exactly N fixed physics steps and renders once, so every captured frame
   * is a distinct, exactly spaced sim state (sim time != wall time while it is on).
   */
  private captureClock = false;
  /** Called after every physics step (tests: per-step penetration accumulators) */
  private postStepHook: ((simTimeSec: number) => void) | null = null;
  /** Pending sim-time waits (see waitSimSettle; lazily created so prototype-built test engines work too) */
  private simWaiters: Array<{
    startSim: number;
    minSim: number;
    maxSim: number;
    check: () => boolean;
    done: boolean;
    timer: ReturnType<typeof setTimeout> | null;
    resolve: () => void;
  }> = [];
  private lastMainViewRenderMs = 0;
  private disposed = false;
  private frameIndex = 0;

  private weatherConfig: WeatherConfig = { ...WEATHER_PRESETS.golden_hour };
  private plantConfig: PlantPhysicsConfig = { ...DEFAULT_PLANT_PHYSICS_CONFIG };
  private fallbackCameraParams: Record<OpticalCameraId, OpticalParams> = {
    wrist: { ...DEFAULT_OPTICAL_PARAMS.wrist },
    mast: { ...DEFAULT_OPTICAL_PARAMS.mast },
    front: { ...DEFAULT_OPTICAL_PARAMS.front },
  };

  private baseVelRemainingSimSec: number | null = null;
  private selectedBerryId: string | null = null;
  private needsFullCameraRefresh = false;
  private hasPrevBinPose = false;
  private listeners = new Set<(snapshot: SimSnapshot) => void>();
  private sseSource: EventSource | null = null;
  private resizeObserver: ResizeObserver | null = null;

  // Reusable scratch transforms to keep animation loop GC-free
  private readonly _armPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  /** Reused platform motion snapshot for trace keyframes (`TraceKeyframe.base.motion`) */
  private _recMotionSnap: Float64Array | null = null;
  /** Pre-switch platform state for an exact guarded mode-switch revert */
  private _modeUndoSnap: Float64Array | null = null;
  private readonly _prevBinPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly _currBinPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly _wristCamPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly _mastCamPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly _frontCamPose: WorldPose = {
    position: new THREE.Vector3(),
    quaternion: new THREE.Quaternion(),
  };
  private readonly _binDropPos = new THREE.Vector3(0, 0.58, 0.145);
  private readonly _sunDir = new THREE.Vector3(0.5, 0.7, 0.5).normalize();
  private readonly _raycaster = new THREE.Raycaster();
  private readonly _ndcVec = new THREE.Vector2();
  private readonly _projVec = new THREE.Vector3();
  private readonly _berryVec = new THREE.Vector3();

  // Reusable zero-allocation collider buffers for the per-frame physics loop
  private readonly _solidCollidersBuf: SolidCollisionPrimitive[] = [];
  private _lastRobotSolids: readonly SolidCollisionPrimitive[] = NO_PRIMS;
  private readonly _rigidObstaclesBuf: SolidCollisionPrimitive[] = [];
  /** Number of leading platform-owned (bin/base) prims in `_rigidObstaclesBuf` (environment prims follow) */
  private _rigidPlatformPrimCount = 0;
  private readonly _debugCollidersBuf: SolidCollisionPrimitive[] = [];
  /**
   * Rigid-contact guard for ALL base/platform motion (INT-4): every platform step that can move anything is
   * swept against the rigid world (arm + hand vs every rigid obstacle; chassis/mast/bin/wheels/legs vs the
   * environment), cut at the contact, and the base is then held still until the next base motion command.
   */
  private readonly baseGuard = new BaseMotionGuard({
    syncWorld: () => this.syncRobotToPlatformForBaseGuard(),
    probeRobot: () => this.robot?.probeRigidPenetration?.() ?? null,
    getSyncedRigidPrims: () => this._rigidObstaclesBuf,
    getSyncedPlatformPrimCount: () => this._rigidPlatformPrimCount,
  });
  private readonly _fallbackGroundPrim: SolidCollisionPrimitive = {
    id: 'sim-ground-plane',
    kind: 'box',
    role: 'ground',
    rigid: true,
    center: [0, -0.05, 0],
    halfExtents: [12.0, 0.05, 12.0],
    quat: [0, 0, 0, 1],
  };

  private harnessCallbacks: {
    runDemo: (targetPickCount?: number) => Promise<void>;
    pickBerryById?: (berryId: string) => Promise<void>;
    stop: () => void;
    getStatus: () => HarnessStatus;
    getTrace: () => HarnessTraceEntry[];
  } | null = null;

  constructor(container: HTMLElement) {
    this.container = container;
    this.physics = new PhysicsWorld();

    // Renderer configured for crisp photorealism + reliable headless capture
    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(container.clientWidth || 1280, container.clientHeight || 720);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.24;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(this.renderer.domElement);

    // Scene & Main Viewport Camera
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x88b4d8);

    if (typeof window !== 'undefined') {
      const urlParams = new URLSearchParams(window.location.search);
      if (urlParams.get('mode') === 'focus') {
        this.initialSceneMode = 'focus';
      }
    }

    const initialPose =
      this.initialSceneMode === 'focus' ? VIEWPORT_PRESETS.focus_lab : VIEWPORT_PRESETS.hero;

    const aspect =
      (container.clientWidth || 1280) / Math.max(container.clientHeight || 720, 1);
    this.mainCamera = new THREE.PerspectiveCamera(42, aspect, 0.03, 120);
    this.mainCamera.position.set(...initialPose.position);

    this.controls = new OrbitControls(this.mainCamera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.07;
    this.controls.minDistance = this.initialSceneMode === 'focus' ? 0.08 : 0.15;
    this.controls.maxDistance = 12.0;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.target.set(...initialPose.target);
    this.controls.update();
    this.smoothedFocusDist = this.mainCamera.position.distanceTo(this.controls.target);

    const drawW = Math.max(1, Math.round((container.clientWidth || 1280) * this.renderer.getPixelRatio()));
    const drawH = Math.max(1, Math.round((container.clientHeight || 720) * this.renderer.getPixelRatio()));
    this.postFx = new PostFXPipeline(this.renderer, drawW, drawH, DEFAULT_POST_FX_CONFIG);

    this.focusLab = new FocusLabScene(this.physics);
    this.scene.add(this.focusLab.group);
    this.scene.add(this.focusLab.debugGroup);

    this.setupFallbackScene();

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);
    window.addEventListener('resize', this.handleResize);

    window.__SIM__ = this;
  }

  private setupFallbackScene(): void {
    const lights = new THREE.Group();
    lights.name = 'fallback-lights';
    const hemi = new THREE.HemisphereLight(0xdbeafe, 0x5c4033, 0.9);
    const sun = new THREE.DirectionalLight(0xfff1d6, 2.2);
    sun.position.set(-4, 6, 4);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    lights.add(hemi, sun);
    this.scene.add(lights);
    this.fallbackLights = lights;

    const groundGeo = new THREE.PlaneGeometry(24, 24);
    const groundMat = new THREE.MeshStandardMaterial({ color: 0x3f4a32, roughness: 0.92 });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    ground.name = 'fallback-ground';
    this.scene.add(ground);
    this.fallbackGround = ground;
  }

  private clearFallbackScene(): void {
    if (this.fallbackLights) {
      this.scene.remove(this.fallbackLights);
      this.fallbackLights = null;
    }
    if (this.fallbackGround) {
      this.scene.remove(this.fallbackGround);
      this.fallbackGround.geometry.dispose();
      (this.fallbackGround.material as THREE.Material).dispose();
      this.fallbackGround = null;
    }
  }

  public async init(
    moduleFactory?: (engine: SimEngine) => Promise<SimEngineModules> | SimEngineModules,
  ): Promise<void> {
    await this.physics.init();
    if (this.disposed) {
      this.physics.dispose();
      return;
    }

    if (moduleFactory) {
      const mods = await moduleFactory(this);
      if (this.disposed) {
        mods.cameras?.dispose();
        mods.plants?.dispose();
        mods.robot?.dispose();
        mods.platform?.dispose();
        mods.environment?.dispose();
        return;
      }
      this.attachModules(mods);
    }

    if (this.initialSceneMode === 'focus') {
      this.setSceneMode('focus');
    }

    // Run one initial settle tick so mounts, matrices, berries & cameras are live on frame 0
    this.stepSimulation(1 / 60);
    if (this.cameras && this.sceneMode !== 'focus') {
      this.refreshAllOpticalCamerasNow();
    }

    this.connectHttpBridge();
    this.startLoop();
    this.emitSnapshot(true);
  }

  public attachModules(mods: SimEngineModules): void {
    if (mods.environment) {
      if (this.environment) {
        this.scene.remove(this.environment.group);
        this.environment.dispose();
      }
      this.clearFallbackScene();
      this.environment = mods.environment;
      this.scene.add(this.environment.group);
      this.environment.setWeather(this.weatherConfig);
      this.environment.setPlantationDensity?.(this.plantConfig.plantationDensity);
    }

    if (mods.platform) {
      if (this.platform) {
        this.scene.remove(this.platform.group);
        this.platform.dispose();
      }
      this.platform = mods.platform;
      this.scene.add(this.platform.group);
    }

    if (mods.robot) {
      if (this.robot) {
        this.scene.remove(this.robot.group);
        this.robot.dispose();
      }
      this.robot = mods.robot;
      this.scene.add(this.robot.group);
      if (this.platform) {
        this.platform.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
      }
      this.robot.setWristLed(this.weatherConfig.wristLedOn);
    }

    if (mods.plants) {
      if (this.plants) {
        this.scene.remove(this.plants.group);
        this.plants.dispose();
      }
      this.plants = mods.plants;
      this.scene.add(this.plants.group);
    }

    if (mods.cameras) {
      if (this.cameras) {
        this.cameras.dispose();
      }
      this.cameras = mods.cameras;
    }

    this.emitSnapshot(true);
  }

  private handleResize = (): void => {
    if (this.disposed) return;
    const width = Math.max(this.container.clientWidth, 1);
    const height = Math.max(this.container.clientHeight, 1);
    this.mainCamera.aspect = width / height;
    this.mainCamera.updateProjectionMatrix();
    this.renderer.setSize(width, height);
    const pr = this.renderer.getPixelRatio();
    this.postFx.setSize(Math.round(width * pr), Math.round(height * pr));
  };

  /**
   * requestAnimationFrame loop with fixed-step physics and a capped main-view render (see FramePacer).
   *  - Physics: 0..6 steps of exactly `framePacer.stepSec` (1/60 s) per frame, so every stepSimulation() gets the
   *    same dt at any display / headless frame rate and sim time tracks wall time 1:1 (wall time past the catch-up
   *    cap is dropped, as the old 50 ms dt clamp did). Paused / replay frames owe no physics time.
   *  - Main view: renders at most `mainViewHz` (60 = display rate up to 60 fps; 2 Hz on `?pacing=pilot` headless
   *    pilot pages) and only when the scene or the orbit camera changed. A stepped frame that skips the main view
   *    flags the shadow map stale, so the next optical capture / rangefinder render (which reuse the main view's
   *    shadow map) re-renders it: on-demand captures always see the current pose and its shadows.
   *  - UI snapshots at `uiHz` (12.5; pilot 2), HTTP bridge state at 2 Hz.
   */
  private startLoop(): void {
    if (this.rafId !== null) return;
    const pacer = this.framePacer;
    pacer.beginFrame(performance.now());
    let sceneDirty = true;
    this.lastMainViewRenderMs = performance.now();
    const tick = (nowMs: number) => {
      if (this.disposed) return;
      this.rafId = requestAnimationFrame(tick);

      const frameSec = pacer.beginFrame(nowMs);
      const dt = Math.min(Math.max(frameSec, 0.001), 0.05);

      if (this.traceReplayer.isActive()) {
        pacer.holdPhysicsClock();
        // True wall delta (the replayer clamps only multi-second stalls): Play stays 1.00x on slow frames. With the
        // capture clock on, only stepReplay() advances the replay (deterministic true-speed capture).
        const advanced = this.captureClock ? false : this.traceReplayer.advance(Math.max(frameSec, 0.001));
        const kf = this.traceReplayer.sampleCurrentKeyframe();
        if (kf) {
          this.applyReplayKeyframe(kf);
        }
        if (this.environment) {
          this.environment.update(dt, this.replaySimTimeSec, this.renderer, this.scene);
        }
        if (advanced) {
          this.emitSnapshot(false);
        }
        sceneDirty = true;
      } else if (this.captureClock) {
        // Capture clock: physics only advances through captureStep()
        pacer.holdPhysicsClock();
      } else if (!this.paused) {
        const steps = pacer.takePhysicsSteps(frameSec);
        for (let i = 0; i < steps; i++) {
          this.stepSimulation(pacer.stepSec);
        }
        if (steps > 0) sceneDirty = true;
      } else {
        // Paused: no physics time is owed; UI / command edits can still change the static scene
        pacer.holdPhysicsClock();
        sceneDirty = true;
      }

      // Main-view render decision (render cap). OrbitControls (damping + queued pointer input) is applied on
      // render-eligible frames only, so the orbit feel matches the <= 60 Hz render rate on any display.
      let renderMainView = false;
      if (pacer.mainViewDue(nowMs)) {
        const cameraMoved = this.controls.update();
        renderMainView = sceneDirty || cameraMoved;
      }
      if (sceneDirty && !renderMainView) {
        // Optical renders run with shadowMap.autoUpdate = false (they reuse the main view's shadow map)
        this.renderer.shadowMap.needsUpdate = true;
      }

      // Optical cameras are demand-driven (CPU): OpticalCameraRig.renderAll() refreshes only cameras a
      // visible CameraDeck tile / inspector is showing (5 Hz tile, 15 Hz inspector, 1 Hz in headless
      // browsers), at most one per call. observe / GET /api/sim/cameras / trace frames and the wrist
      // rangefinder always render fresh on demand (captureCamera / getCenterRangefinderM).
      // A lighting/weather/platform change or a finished tool call marks every camera dirty (no eager
      // all-camera re-render) so live tiles re-render once the environment has stepped. While paused the scene is static,
      // so previews refresh only every 30th frame. Skipped during Read-Only Replay (TracePlayer shows
      // recorded PNGs) and in Physics Focus Lab mode (explicit captureCamera() only).
      // Pilot pacing (no viewer) skips the tile previews but keeps the camera poses synced, which the
      // rangefinder's own on-demand render relies on.
      if (this.cameras && !this.traceReplayer.isActive() && this.sceneMode !== 'focus') {
        if (this.needsFullCameraRefresh && !this.paused) {
          this.needsFullCameraRefresh = false;
          this.cameras.markAllDirty?.();
        }
        if (this.frameIndex % (this.paused ? 30 : 2) === 0) {
          if (pacer.config.livePreviews) {
            this.syncAndRenderOpticalCameras();
          } else {
            this.syncCameraPoses();
          }
        }
      }

      if (renderMainView && !this.captureClock) {
        this.renderMainViewNow(nowMs);
        pacer.markMainViewRendered(nowMs);
        sceneDirty = false;
      }
      this.frameIndex++;

      // Throttled UI state updates (~12 Hz; pilot pages 2 Hz)
      if (pacer.takeUiTick(nowMs)) {
        this.emitSnapshot(false);
      }

      // Periodic HTTP bridge state sync (~2 Hz)
      if (pacer.takeBridgeTick(nowMs)) {
        this.pushStateToBridge();
      }
    };
    this.rafId = requestAnimationFrame(tick);
  }

  /** Renders the main viewport now (PostFX or the Focus Lab direct path) and updates the rolling main-view fps */
  private renderMainViewNow(nowMs: number, fixedDtSec?: number): void {
    // Capture frames use their exact sim spacing (deterministic focus smoothing), live frames the wall delta
    const renderDt =
      fixedDtSec !== undefined
        ? Math.min(Math.max(fixedDtSec, 0.001), 0.05)
        : Math.min(Math.max((nowMs - this.lastMainViewRenderMs) / 1000, 0.001), 0.05);
    this.lastMainViewRenderMs = nowMs;
    // Dynamically track focal distance to OrbitControls target for Hero/Arm/Berry/Bin bokeh
    const targetFocusDist = THREE.MathUtils.clamp(
      this.mainCamera.position.distanceTo(this.controls.target),
      0.22,
      6.0,
    );
    this.smoothedFocusDist +=
      (targetFocusDist - this.smoothedFocusDist) * Math.min(1, renderDt * 14);

    if (this.sceneMode === 'focus' && !this.postFx.getConfig().enabled) {
      this.renderer.setRenderTarget(null);
      this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
      this.renderer.toneMappingExposure = 1.15;
      this.renderer.render(this.scene, this.mainCamera);
    } else {
      this.postFx.render(
        this.renderer,
        this.scene,
        this.mainCamera,
        this.smoothedFocusDist,
        this.computeWeatherExposure(),
      );
    }

    // Rolling main-view FPS over the last 12 rendered frames (what a viewer sees; ~2 on pilot pages)
    this.frameTimestamps.push(nowMs);
    if (this.frameTimestamps.length > 12) {
      this.frameTimestamps.shift();
    }
    if (this.frameTimestamps.length >= 2) {
      const spanSec =
        (this.frameTimestamps[this.frameTimestamps.length - 1] - this.frameTimestamps[0]) / 1000;
      if (spanSec > 0.001) {
        const rollingFps = (this.frameTimestamps.length - 1) / spanSec;
        this.fps = Math.min(240, Math.max(1, Math.round(rollingFps)));
      }
    }
  }

  /** Capture clock on / off (see `captureClock`); turning it off restarts real-time stepping without a catch-up burst */
  public setCaptureClock(enabled: boolean): void {
    this.captureClock = enabled;
    this.framePacer.holdPhysicsClock();
  }

  public isCaptureClock(): boolean {
    return this.captureClock;
  }

  /**
   * Capture clock only: advances exactly `steps` fixed physics steps (framePacer.stepSec each, 1/60 s by default),
   * lets `beforeRender` move the viewport camera, then renders the main view once, synchronously, so a following CDP
   * screenshot shows exactly this sim state. 2 steps per call = one distinct 30 fps video frame per 1/30 s of sim.
   */
  public captureStep(steps = 2, beforeRender?: () => void): { simTimeSec: number; steps: number } {
    const n = Math.max(0, Math.min(12, Math.round(Number(steps) || 0)));
    let ran = 0;
    if (this.captureClock && !this.traceReplayer.isActive() && !this.paused) {
      for (let i = 0; i < n; i++) {
        this.stepSimulation(this.framePacer.stepSec);
        ran++;
      }
    }
    if (beforeRender) beforeRender();
    this.controls.update();
    this.renderMainViewNow(performance.now(), Math.max(1, ran) * this.framePacer.stepSec);
    return { simTimeSec: this.simTimeSec, steps: ran };
  }

  /**
   * Read-Only Replay: advances Play by exactly `realDtSec` of viewer time (speed and Skip-Think-Gaps applied; motion
   * plays at 1.00x of the recorded sim time), poses the scene and renders the main view once, synchronously. With
   * the capture clock on, this is the only thing that advances the replay, so 1/30 s per call gives a true-speed
   * 30 fps capture independent of page frame timing.
   */
  public stepReplay(realDtSec: number, beforeRender?: () => void): { playheadMs: number; playheadSimSec: number | null } {
    if (this.traceReplayer.isActive()) {
      this.traceReplayer.advance(Math.max(0, Number(realDtSec) || 0));
      const kf = this.traceReplayer.sampleCurrentKeyframe();
      if (kf) this.applyReplayKeyframe(kf);
      if (this.environment) {
        this.environment.update(Math.max(0.001, Math.min(0.05, realDtSec)), this.replaySimTimeSec, this.renderer, this.scene);
      }
      if (beforeRender) beforeRender();
      this.controls.update();
      this.renderMainViewNow(performance.now(), Math.max(0.001, realDtSec));
      this.emitSnapshot(false);
    }
    const st = this.traceReplayer.getState();
    return { playheadMs: st.playheadMs, playheadSimSec: st.playheadSimSec ?? null };
  }

  /** Test hook called after every physics step with the new sim time (null clears it) */
  public setPostStepHook(fn: ((simTimeSec: number) => void) | null): void {
    this.postStepHook = typeof fn === 'function' ? fn : null;
  }

  /** Loop pacing diagnostics: fixed step, render cap and measured steps / renders / sim-to-wall rate */
  public getFramePacerStats(): FramePacerStats {
    return this.framePacer.getStats();
  }

  private stepPlatformWithBinCarrier(stepDt: number, elapsedSec: number): void {
    if (this.baseVelRemainingSimSec !== null) {
      this.baseVelRemainingSimSec -= stepDt;
      if (this.baseVelRemainingSimSec <= 0) {
        this.baseVelRemainingSimSec = null;
        this.platform?.setVelocityCommand({ vx: 0, vy: 0, yawRate: 0 });
      }
    }
    if (!this.platform) return;
    // Collision-guarded platform step: never carries the arm/hand or the platform body through a rigid obstacle
    if (this.baseGuard.step(this.platform, stepDt, elapsedSec, this.simTimeSec)) {
      // Contact stop: drop the rest of a timed move_base so it cannot resume the push
      this.baseVelRemainingSimSec = null;
    }
    this.platform.getBinMountTransform(this._currBinPose);
    if (this.hasPrevBinPose && this.plants?.applyBinCarrierTransform) {
      const posMovedSq = this._currBinPose.position.distanceToSquared(this._prevBinPose.position);
      const quatDot = Math.abs(this._currBinPose.quaternion.dot(this._prevBinPose.quaternion));
      if (posMovedSq > 1e-10 || quatDot < 0.9999995) {
        this.plants.applyBinCarrierTransform(this._prevBinPose, this._currBinPose, stepDt);
      }
    }
    this._prevBinPose.position.copy(this._currBinPose.position);
    this._prevBinPose.quaternion.copy(this._currBinPose.quaternion);
    this.hasPrevBinPose = true;
  }

  private stepSimulation(dt: number): void {
    const startSimSec = this.simTimeSec;
    this.simTimeSec += dt;
    const isFocus = this.sceneMode === 'focus';

    const baseMoving =
      !isFocus &&
      Boolean(this.platform?.getState().isMoving || this.baseVelRemainingSimSec !== null);
    const motionSubSteps = baseMoving && dt > 0.022 ? Math.min(3, Math.ceil(dt / 0.0167)) : 1;
    const subDt = dt / motionSubSteps;

    // 1. Update mobile base gait & carrier-locked HarvestBin (orchard mode only)
    if (!isFocus) {
      if (motionSubSteps === 1) {
        this.stepPlatformWithBinCarrier(dt, this.simTimeSec);
      } else {
        this.stepPlatformWithBinCarrier(subDt, startSimSec + subDt);
      }
    }

    // 2. Mount, supply rigid obstacles & step SO-101 arm + Amazing Hand
    if (this.robot) {
      if (isFocus) {
        this.focusLab.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
      } else if (this.platform) {
        this.platform.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
      }
      if (this.robot.setRigidObstacles) {
        this.robot.setRigidObstacles(this.collectRigidObstacles());
      }
      this.robot.update(dt, this.simTimeSec);
    }

    // 3. Update environment sky, sun, dynamic PMREM, rain & turbulent wind field (orchard mode)
    //    or keep clean dry studio lighting in Focus Lab mode
    if (isFocus) {
      if (this.plants) {
        this.plants.setWetness(0);
        this.syncPlantLighting();
      }
    } else if (this.environment) {
      const envWithFocus = this.environment as IEnvironmentModule & {
        setShadowFocusPoint?: (x: number, y: number, z: number) => void;
      };
      if (this.platform && typeof envWithFocus.setShadowFocusPoint === 'function') {
        const bp = this.platform.getState().position;
        envWithFocus.setShadowFocusPoint(bp[0] + 0.28, 0.52, bp[2] - 0.1);
      }
      this.environment.update(dt, this.simTimeSec, this.renderer, this.scene);
      const wetness = this.environment.getWetness();
      if (this.plants) {
        this.plants.setWetness(wetness);
        this.syncPlantLighting();
      }
    }

    // 4. Collect all world-space solid collision primitives
    //    and couple true soft-body finger-vs-berry contact & zero-clipping leaf parting
    if (this.plants) {
      const solidObstacles = this.collectAllSolidColliders();
      this.plants.setSolidObstacles?.(solidObstacles);
      // Rigid trellis (steel wires, posts, crossbars) for hanging berries only: the canes keep their own wire proxies
      this.plants.setStaticBerryKeepOut?.(
        !isFocus && this.environment?.getSolidColliders ? this.environment.getSolidColliders() : NO_PRIMS,
      );

      if (this.robot) {
        const grip = this.robot.getGripInteraction();
        const fingertipPositions = this.robot.getFingertipPositions();
        const interactionRes = this.plants.updateHandInteraction(
          {
            ...grip,
            fingertipPositions,
          },
          dt,
        );
        this.robot.setHeldBerry(interactionRes.heldBerryId);
      }

      this.plants.update(dt, this.simTimeSec, isFocus ? undefined : this.environment?.windField);

      // Route real per-finger viscoelastic berry contact forces, surface depth stops & rupture stains back to Amazing Hand
      if (this.plants.getFingerContactFeedback) {
        const fb = this.plants.getFingerContactFeedback();
        this.lastFingerFeedback = fb;
        this.robot?.setExternalFingerContacts?.(
          fb.forcesN,
          fb.anyRuptured,
          fb.fingerStains,
          fb.contactDepthM,
          fb.debugContacts,
        );
      }

      if (this.physicsDebug) {
        this.focusLab.updateDebugOverlay(
          this.collectDebugColliders(),
          this.plants.getBerries(),
          this.lastFingerFeedback,
        );
      }
    }

    // 5. Step Rapier3D physics world (120Hz substeps; interleaved with carrier motion when walking)
    if (motionSubSteps === 1) {
      this.physics.step(dt);
    } else {
      this.physics.step(subDt);
      for (let s = 1; s < motionSubSteps; s++) {
        // Guarded like the first sub-step (probes the arm pose robot.update just committed)
        this.stepPlatformWithBinCarrier(subDt, startSimSec + subDt * (s + 1));
        if (this.robot && this.platform) {
          this.platform.getArmMountTransform(this._armPose);
          this.robot.setBaseMountTransform(this._armPose);
        }
        this.physics.step(subDt);
      }
    }

    // 6. Enforce exact in-bin containment & pair separation (harvest bin only), then sync berry containment status.
    if (this.plants) {
      if (isFocus) {
        this.plants.syncBinContainment((pos) => this.focusLab.containsBerryInCatchTray(pos), dt);
      } else if (this.platform) {
        const platform = this.platform;
        if (this.plants.constrainBinnedBerries && platform.getBinInteriorBounds) {
          platform.getBinMountTransform(this._currBinPose);
          this.plants.constrainBinnedBerries(
            this._currBinPose,
            platform.getBinInteriorBounds(),
            (pos) => platform.containsBerryInBin(pos),
            dt,
            motionSubSteps === 1 ? this._lastRobotSolids : this.robot?.getSolidColliders?.(),
          );
        }
        this.plants.syncBinContainment((pos) => platform.containsBerryInBin(pos), dt);
        const berries = this.plants.getBerries();
        for (const b of berries) {
          if (b.state === 'binned') {
            platform.registerBinnedBerry(b.id);
          } else {
            platform.unregisterBinnedBerry(b.id);
          }
        }
      }
    }

    // 7. Sample compact keyframe if TraceRecorder session is active. The cheap gate runs first so the full
    //    source (arm/hand clones + plant replay snapshot) is only built on recorded frames; the arm/hand and
    //    base rigid-contact state drive the recorder's contact-edge / contact-dense sampling (INT-5).
    if (this.traceRecorder.isRecording()) {
      const rigidCol = this.robot?.peekRigidCollisionState
        ? this.robot.peekRigidCollisionState()
        : this.robot?.getRigidCollisionState
          ? this.robot.getRigidCollisionState()
          : null;
      // Per-frame base contact (step cut at / moving in contact), NOT the latched contact hold: free arm motion
      // while the base stays parked at a contact must keep the normal ~8 Hz cadence (RH-2)
      const baseContact = this.baseGuard.isContactStep(this.simTimeSec);
      // A falling / landing berry is keyframed every frame (60 Hz) so replay follows its ballistic arc (E2E-V2)
      const berryInFlight = this.plants?.hasFallingBerry?.() ?? false;
      if (this.traceRecorder.frameNeedsSample(this.simTimeSec, rigidCol, baseContact, berryInFlight)) {
        const source = this.buildKeyframeSampleSource();
        source.rigidCollision = rigidCol;
        source.baseContact = baseContact;
        source.berryInFlight = berryInFlight;
        this.traceRecorder.maybeSample(source);
      }
    }

    this.runSimWaiters();

    if (this.postStepHook) {
      try {
        this.postStepHook(this.simTimeSec);
      } catch {
        // a broken test hook must never break the physics loop
      }
    }
  }

  /**
   * Collects world-space solid collision primitives consumed by plant leaf parting & soft-body contact.
   * Excludes static `ground`, `pot`, and `post` rigid obstacles (per `#352`) so CanePhysics never pushes
   * roots/canes away from their own soil bed, lab pot, or trellis posts.
   */
  private collectAllSolidColliders(): SolidCollisionPrimitive[] {
    const out = this._solidCollidersBuf;
    out.length = 0;
    if (this.robot?.getSolidColliders) {
      const rCols = this.robot.getSolidColliders();
      this._lastRobotSolids = rCols;
      for (let i = 0; i < rCols.length; i++) out.push(rCols[i]);
    } else {
      this._lastRobotSolids = NO_PRIMS;
    }
    if (this.sceneMode === 'focus') {
      const fCols = this.focusLab.getSolidColliders();
      for (let i = 0; i < fCols.length; i++) {
        const p = fCols[i];
        if (p.role === 'ground' || p.role === 'pot' || p.role === 'post') continue;
        out.push(p);
      }
      return out;
    }
    if (this.platform?.getSolidColliders) {
      const pCols = this.platform.getSolidColliders();
      for (let i = 0; i < pCols.length; i++) {
        const p = pCols[i];
        if (p.role === 'ground' || p.role === 'pot' || p.role === 'post') continue;
        // Inner rigid HarvestBin OBBs are fully enclosed by the non-rigid foliage guard; skip the 9 redundant checks
        if (p.role === 'bin' && p.rigid === true) continue;
        out.push(p);
      }
    }
    if (this.environment?.getSolidColliders) {
      const eCols = this.environment.getSolidColliders();
      for (let i = 0; i < eCols.length; i++) {
        const p = eCols[i];
        if (p.role === 'ground' || p.role === 'pot' || p.role === 'post') continue;
        // The thin rigid steel wire capsules exist for the robot only: canes keep seeing exactly the enclosing
        // 8 mm plant-side wire proxies (their rest-overlap exemption + cost stay unchanged)
        if (p.role === 'wire' && p.rigid === true) continue;
        out.push(p);
      }
    }
    return out;
  }

  /**
   * Collects world-space RIGID non-yielding obstacles that physically block SO-101 arm & Amazing Hand motion
   * (bin walls/rim/floor, chassis/mast/wheels/legs, ground/raised beds, trellis posts/crossbars/steel wires,
   * Focus Lab tray/pedestal/pot). Platform-owned prims come first (`_rigidPlatformPrimCount`), then the
   * environment, so the base-motion guard can check the platform body against the environment.
   * Zero per-frame array allocations (reuses `_rigidObstaclesBuf`).
   */
  private collectRigidObstacles(): SolidCollisionPrimitive[] {
    const out = this._rigidObstaclesBuf;
    out.length = 0;
    this._rigidPlatformPrimCount = 0;
    let hasGround = false;

    if (this.sceneMode === 'focus') {
      const fCols = this.focusLab.getSolidColliders();
      for (let i = 0; i < fCols.length; i++) {
        const p = fCols[i];
        if (p.rigid === false) continue;
        out.push(p);
        if (p.role === 'ground') hasGround = true;
      }
      if (!hasGround) out.push(this._fallbackGroundPrim);
      return out;
    }

    if (this.platform?.getSolidColliders) {
      const pCols = this.platform.getSolidColliders();
      for (let i = 0; i < pCols.length; i++) {
        const p = pCols[i];
        if (p.rigid === true || (p.rigid !== false && (p.role === 'bin' || p.role === 'base'))) {
          out.push(p);
        }
      }
    }
    this._rigidPlatformPrimCount = out.length;
    if (this.environment?.getSolidColliders) {
      const eCols = this.environment.getSolidColliders();
      for (let i = 0; i < eCols.length; i++) {
        const p = eCols[i];
        if (p.rigid === true || (p.rigid !== false && (p.role === 'post' || p.role === 'ground'))) {
          out.push(p);
          if (p.role === 'ground') hasGround = true;
        }
      }
    }
    if (!hasGround) {
      out.push(this._fallbackGroundPrim);
    }
    return out;
  }

  /** Union of robot colliders + rigid obstacles (reusing `_debugCollidersBuf`) for PhysicsDebugOverlay. */
  private collectDebugColliders(): SolidCollisionPrimitive[] {
    const out = this._debugCollidersBuf;
    out.length = 0;
    if (this.robot?.getSolidColliders) {
      const rCols = this.robot.getSolidColliders();
      for (let i = 0; i < rCols.length; i++) out.push(rCols[i]);
    }
    const rigidCols = this.collectRigidObstacles();
    for (let i = 0; i < rigidCols.length; i++) {
      out.push(rigidCols[i]);
    }
    return out;
  }

  public getSolidColliders(): SolidCollisionPrimitive[] {
    return [...this.collectAllSolidColliders()];
  }

  public getRigidObstacles(): SolidCollisionPrimitive[] {
    return [...this.collectRigidObstacles()];
  }

  public getRigidCollisionState(): RigidCollisionState {
    if (this.robot?.getRigidCollisionState) {
      return this.robot.getRigidCollisionState();
    }
    return {
      stalled: false,
      contact: false,
      sliding: false,
      noProgressSec: 0,
      contactRole: null,
      contactLink: null,
      maxPenetrationM: 0,
    };
  }

  /**
   * Arm/hand rigid-contact fields shared by every arm & hand tool result:
   * blockedByCollision = CONFIRMED stall, inRigidContact = contact limited motion this frame (may be sliding).
   */
  private getRigidContactReport(): {
    blockedByCollision: boolean;
    inRigidContact: boolean;
    contactRole: string | null;
    contactLink: string | null;
  } {
    const rigidCol = this.getRigidCollisionState();
    return {
      blockedByCollision: rigidCol.stalled,
      inRigidContact: rigidCol.contact,
      contactRole: rigidCol.contactRole,
      contactLink: rigidCol.contactLink,
    };
  }

  /**
   * Hand-tool (set_hand_grasp / set_hand_fingers) rigid-contact fields. `blockedByCollision` / `inRigidContact` /
   * `contactRole` / `contactLink` describe the FINGERS only (a finger stopped by a rim / wire / post, and whether
   * that stop became a confirmed stall), so closing freely while the arm rests on an obstacle reports no block.
   * The arm+hand state the arm tools report is passed separately as `arm*`.
   */
  private getHandRigidContactReport(): {
    blockedByCollision: boolean;
    inRigidContact: boolean;
    contactRole: string | null;
    contactLink: string | null;
    armBlockedByCollision: boolean;
    armInRigidContact: boolean;
    armContactRole: string | null;
    armContactLink: string | null;
  } {
    const rc = this.getRigidCollisionState();
    const fingersContact = rc.fingersContact === true;
    return {
      blockedByCollision: rc.fingersStalled === true,
      inRigidContact: fingersContact,
      contactRole: fingersContact ? (rc.fingerContactRole ?? null) : null,
      contactLink: fingersContact ? (rc.fingerContactLink ?? null) : null,
      armBlockedByCollision: rc.stalled,
      armInRigidContact: rc.contact,
      armContactRole: rc.contactRole,
      armContactLink: rc.contactLink,
    };
  }

  /** Mobile-base rigid-contact state (see `BaseCollisionState`): fresh copy, safe to keep */
  public getBaseCollisionState(): BaseCollisionState {
    const s = this.baseGuard.getState();
    return {
      blocked: s.blocked,
      contactRole: s.contactRole,
      contactLink: s.contactLink,
      maxPenetrationM: s.maxPenetrationM,
      simTimeSec: s.simTimeSec,
    };
  }

  /**
   * BaseMotionGuard host (zero alloc): re-mount the arm on the platform's CURRENT arm mount, reload the robot's
   * rigid obstacles (platform prims first, then environment) and probe the current arm + hand pose.
   */
  private syncRobotToPlatformForBaseGuard(): RigidPenetrationProbe | null {
    const obstacles = this.collectRigidObstacles();
    const robot = this.robot;
    if (!robot || !this.platform) return null;
    this.platform.getArmMountTransform(this._armPose);
    robot.setBaseMountTransform(this._armPose);
    if (!robot.setRigidObstacles || !robot.probeRigidPenetration) return null;
    robot.setRigidObstacles(obstacles);
    return robot.probeRigidPenetration();
  }

  public getLeafPenetrationStats(): {
    checkedLeaves: number;
    penetratingBin: number;
    penetratingHand: number;
    maxPenetrationM: number;
  } | null {
    return this.plants?.getLeafPenetrationStats ? this.plants.getLeafPenetrationStats() : null;
  }

  public getPlantPenetrationStats(): PlantPenetrationStats | null {
    if (this.plants?.getPlantPenetrationStats) {
      return this.plants.getPlantPenetrationStats();
    }
    const leaf = this.getLeafPenetrationStats();
    if (!leaf) return null;
    return {
      checkedLeaves: leaf.checkedLeaves,
      penetratingBin: leaf.penetratingBin,
      penetratingHand: leaf.penetratingHand,
      maxLeafPenetrationM: leaf.maxPenetrationM,
      maxCanePenetrationM: 0,
      maxCalyxPenetrationM: 0,
      maxNonGraspedBerryPenetrationM: 0,
    };
  }

  private computeAmbientLightScale(): number {
    if (this.environment?.getAmbientLightScale) {
      return THREE.MathUtils.clamp(this.environment.getAmbientLightScale(), 0, 1);
    }
    const elev = this.weatherConfig.sunElevationDeg;
    const cloud = this.weatherConfig.cloudCover;
    const sunElevFactor = THREE.MathUtils.smoothstep(elev, -1, 24);
    const cloudAtten = 1 - cloud * 0.42;
    const rainAtten = 1 - this.weatherConfig.rainIntensity * 0.25;
    return THREE.MathUtils.clamp(sunElevFactor * cloudAtten * rainAtten, 0.03, 1.0);
  }

  private computeWeatherExposure(): number {
    const baseExp = this.postFx.getConfig().exposure;
    // Gentle weather-aware exposure offset around user's PostFX exposure
    if (this.weatherConfig.preset === 'dusk' || this.weatherConfig.sunElevationDeg < 5) {
      return baseExp * 1.06;
    }
    if (this.weatherConfig.preset === 'midday_sun') {
      return baseExp * 0.96;
    }
    if (this.weatherConfig.preset === 'light_rain') {
      return baseExp * 0.94;
    }
    if (this.weatherConfig.preset === 'overcast') {
      return baseExp * 0.96;
    }
    return baseExp;
  }

  private syncPlantLighting(): void {
    if (!this.plants) return;
    if (this.sceneMode === 'focus') {
      this.plants.setAmbientLightScale?.(0.92);
      if (this.plants.setSunLighting) {
        this.focusLab.getStudioLightDir(this._sunDir);
        this.plants.setSunLighting(this._sunDir, 2.45, 0.92);
      }
      return;
    }
    const ambientScale = this.computeAmbientLightScale();
    this.plants.setAmbientLightScale?.(ambientScale);
    if (this.environment && this.plants.setSunLighting) {
      this._sunDir.copy(this.environment.sunLight.position).normalize();
      this.plants.setSunLighting(this._sunDir, this.environment.sunLight.intensity, ambientScale);
    }
  }

  private syncCameraPoses(): void {
    if (!this.cameras) return;
    if (this.robot) {
      this.robot.getWristCameraTransform(this._wristCamPose);
      this.cameras.setCameraPose('wrist', this._wristCamPose);
    }
    if (this.platform) {
      this.platform.getMastCameraTransform(this._mastCamPose);
      this.cameras.setCameraPose('mast', this._mastCamPose);

      this.platform.getFrontCameraTransform(this._frontCamPose);
      this.cameras.setCameraPose('front', this._frontCamPose);
    }
  }

  private syncAndRenderOpticalCameras(onlyId?: OpticalCameraId): void {
    if (!this.cameras) return;
    this.syncCameraPoses();
    if (onlyId) {
      this.cameras.renderCamera(onlyId, this.renderer, this.scene, this.simTimeSec);
    } else {
      this.cameras.renderAll(this.renderer, this.scene, this.simTimeSec);
    }
    this.renderer.setRenderTarget(null);
  }

  private refreshAllOpticalCamerasNow(): void {
    if (!this.cameras) return;
    this.cameras.markAllDirty?.();
    this.syncCameraPoses();
    for (const id of OPTICAL_CAMERA_IDS) {
      this.cameras.renderCamera(id, this.renderer, this.scene, this.simTimeSec);
    }
    this.renderer.setRenderTarget(null);
  }

  /**
   * Marks every optical camera stale. Live tiles re-render on demand from the render loop and every capture path
   * (observe, GET /api/sim/cameras, trace frames, rangefinder) renders fresh via captureCamera(), so the eager
   * all-camera re-render (`immediate`) is only needed where a caller reads the rig's cached canvases right away.
   */
  private markAllOpticalCamerasDirty(immediate = false): void {
    this.cameras?.markAllDirty?.();
    this.needsFullCameraRefresh = true;
    if (immediate && this.cameras && !this.disposed) {
      this.refreshAllOpticalCamerasNow();
    }
  }

  // ============================================================================
  // SimController Implementation
  // ============================================================================

  public getState(): SimSnapshot {
    const arm = this.robot ? this.robot.getArmState() : makeEmptyArmState();
    const hand = this.robot ? this.robot.getHandState() : makeEmptyHandState();
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const berries: BerryInfo[] = this.plants ? this.plants.getBerries() : [];
    const harvest: HarvestStats = this.plants
      ? this.plants.getHarvestStats()
      : {
          ripeTotal: 0,
          totalBerries: 0,
          pickedCount: 0,
          binnedCount: 0,
          bruisedCount: 0,
          droppedCount: 0,
          averageQuality: 100,
        };
    const weather = this.environment ? this.environment.getWeather() : { ...this.weatherConfig };
    const plantConfig = this.plants ? this.plants.getConfig() : { ...this.plantConfig };
    const cameras = this.cameras
      ? this.cameras.getAllParams()
      : {
          wrist: { ...this.fallbackCameraParams.wrist },
          mast: { ...this.fallbackCameraParams.mast },
          front: { ...this.fallbackCameraParams.front },
        };

    if (this.sceneMode === 'focus') {
      this.focusLab.getCatchTrayDropTargetWorldPos(this._binDropPos);
    } else if (this.platform) {
      this.platform.getBinDropTargetWorldPos(this._binDropPos);
    }

    return {
      simTimeSec: this.traceReplayer.isActive() ? this.replaySimTimeSec : this.simTimeSec,
      fps: Math.max(1, Math.round(this.fps)),
      paused: this.paused,
      physicsReady: this.physics.ready,
      sceneMode: this.sceneMode,
      physicsDebug: this.physicsDebug,
      focusScenarioRunning: this.focusScenarioRunning,
      fingerContactFeedback: this.lastFingerFeedback ?? undefined,
      arm,
      hand,
      base,
      harvest: this.traceReplayer.isActive() && this.replayHarvestStats ? { ...this.replayHarvestStats } : harvest,
      berries,
      selectedBerryId: this.selectedBerryId,
      weather,
      postFx: this.postFx.getConfig(),
      plantConfig,
      plantStats: this.plants?.getPlantStats
        ? this.plants.getPlantStats()
        : {
            caneCount: 0,
            interactiveBerryCount: berries.length,
            visualBerryCount: berries.length,
          },
      cameras,
      caneMaxDeflectionM: this.plants ? this.plants.getMaxCaneDeflectionM() : 0,
      binWorldPos: [this._binDropPos.x, this._binDropPos.y, this._binDropPos.z],
      harnessStatus: this.getHarnessStatus(),
      recording: this.traceRecorder.isRecording(),
      replay: this.traceReplayer.getState(),
      loadedModules: {
        environment: this.environment !== null,
        platform: this.platform !== null,
        robot: this.robot !== null,
        plants: this.plants !== null,
        cameras: this.cameras !== null,
      },
    };
  }

  public subscribe(listener: (snapshot: SimSnapshot) => void): () => void {
    this.listeners.add(listener);
    listener(this.getState());
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emitSnapshot(force: boolean): void {
    if (this.listeners.size === 0 && !force) return;
    const snap = this.getState();
    for (const fn of this.listeners) {
      try {
        fn(snap);
      } catch (err) {
        console.error('[SimEngine] subscriber error:', err);
      }
    }
  }

  // ============================================================================
  // Coordinate Frame Helpers (Mobile-Base Robot Frame <-> World Frame)
  // Mobile-base local frame: origin = (base.x, 0, base.z), rotated by base.yaw:
  //   +X = right (into hero berry bush), +Y = up from ground, +Z = rear (toward HarvestBin)
  // ============================================================================

  private robotBaseToWorld(localPos: THREE.Vector3): THREE.Vector3 {
    if (this.sceneMode === 'focus') {
      return localPos.clone();
    }
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const cosY = Math.cos(base.yaw);
    const sinY = Math.sin(base.yaw);
    const wx = base.position[0] + localPos.x * cosY + localPos.z * sinY;
    const wy = localPos.y;
    const wz = base.position[2] - localPos.x * sinY + localPos.z * cosY;
    return new THREE.Vector3(wx, wy, wz);
  }

  private worldToRobotBase(worldPos: THREE.Vector3): THREE.Vector3 {
    if (this.sceneMode === 'focus') {
      return worldPos.clone();
    }
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const dx = worldPos.x - base.position[0];
    const dz = worldPos.z - base.position[2];
    const cosY = Math.cos(base.yaw);
    const sinY = Math.sin(base.yaw);
    return new THREE.Vector3(dx * cosY - dz * sinY, worldPos.y, dx * sinY + dz * cosY);
  }

  private worldDirToRobotBase(worldDir: THREE.Vector3): THREE.Vector3 {
    if (this.sceneMode === 'focus') {
      return worldDir.clone().normalize();
    }
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const cosY = Math.cos(base.yaw);
    const sinY = Math.sin(base.yaw);
    return new THREE.Vector3(
      worldDir.x * cosY - worldDir.z * sinY,
      worldDir.y,
      worldDir.x * sinY + worldDir.z * cosY,
    ).normalize();
  }

  private getWorldWristOpticalBasis(): {
    origin: THREE.Vector3;
    forward: THREE.Vector3;
    right: THREE.Vector3;
    up: THREE.Vector3;
  } {
    if (this.robot?.getWristOpticalBasis) {
      return this.robot.getWristOpticalBasis();
    }
    const pose: WorldPose = {
      position: new THREE.Vector3(),
      quaternion: new THREE.Quaternion(),
    };
    if (this.robot) {
      this.robot.getWristCameraTransform(pose);
    }
    return {
      origin: pose.position.clone(),
      forward: new THREE.Vector3(0, 0, -1).applyQuaternion(pose.quaternion).normalize(),
      right: new THREE.Vector3(1, 0, 0).applyQuaternion(pose.quaternion).normalize(),
      up: new THREE.Vector3(0, 1, 0).applyQuaternion(pose.quaternion).normalize(),
    };
  }

  /**
   * Polls (40 ms wall) until `checkDone()` after at least `minSimSec` of sim time, or a sim/wall timeout.
   * Arm waits pass `isArmSettled`, whose only early exit is a CONFIRMED rigid stall (`stalled`): an arm that
   * is merely touching or sliding along an obstacle (`contact` / `sliding`) keeps being waited for.
   */
  /**
   * Sim-time wait evaluated after EVERY physics step (stepSimulation -> runSimWaiters), so a tool returns on the exact
   * frame its condition holds, independent of wall-clock timer jitter / frame pacing (QS-7: polling every 40 ms wall
   * made scenario timing, and with it the physics, differ run to run). `maxWallMs` stays a wall-clock safety net.
   */
  private waitSimSettle(
    checkDone: () => boolean,
    maxSimSec: number,
    maxWallMs = 25000,
    minSimSec = 0.08,
  ): Promise<void> {
    return this.addSimWaiter(checkDone, minSimSec, maxSimSec, maxWallMs);
  }

  private addSimWaiter(check: () => boolean, minSimSec: number, maxSimSec: number, maxWallMs: number): Promise<void> {
    if (this.disposed || this.traceReplayer.isActive()) return Promise.resolve();
    return new Promise<void>((resolve) => {
      const waiter = {
        startSim: this.simTimeSec,
        minSim: minSimSec,
        maxSim: maxSimSec,
        check,
        done: false,
        timer: null as ReturnType<typeof setTimeout> | null,
        resolve: () => {
          if (waiter.done) return;
          waiter.done = true;
          if (waiter.timer !== null) clearTimeout(waiter.timer);
          resolve();
        },
      };
      waiter.timer = setTimeout(() => waiter.resolve(), maxWallMs);
      (this.simWaiters ??= []).push(waiter);
    });
  }

  /** Resolves every sim waiter whose condition holds / whose sim budget ran out (called after each physics step) */
  private runSimWaiters(): void {
    if (!this.simWaiters || this.simWaiters.length === 0) return;
    let w = 0;
    for (let i = 0; i < this.simWaiters.length; i++) {
      const sw = this.simWaiters[i];
      if (!sw.done) {
        const elapsed = this.simTimeSec - sw.startSim;
        let finish = elapsed >= sw.maxSim - 1e-9;
        if (!finish && elapsed >= sw.minSim - 1e-9) {
          try {
            finish = sw.check();
          } catch {
            finish = true;
          }
        }
        if (finish) sw.resolve();
      }
      if (!sw.done) this.simWaiters[w++] = sw;
    }
    this.simWaiters.length = w;
  }

  /** Releases every pending sim wait (replay entered / engine disposed: physics no longer steps) */
  private flushSimWaiters(): void {
    if (!this.simWaiters) return;
    const all = this.simWaiters.splice(0);
    for (const sw of all) sw.resolve();
  }

  /**
   * World position of the point IK targets drive onto (the IK tool point / anatomical grasp pocket). With a closed
   * hand the reported grasp-centre estimate sits up to ~11 mm from it, so relative moves and tracking error must use
   * this point or every move_arm_delta would add that offset (a zero delta walked a closed hand ~10 mm per call).
   */
  private getArmToolWorldPos(out: THREE.Vector3): THREE.Vector3 {
    if (!this.robot) return out.set(0, 0, 0);
    return this.robot.getIKToolWorldPos ? this.robot.getIKToolWorldPos(out) : this.robot.getGraspCenterWorldPos(out);
  }

  /**
   * True when the arm's servo encoders / IK state show it is held short of its commanded target
   * (any joint > 0.016 rad from its goal — safely above the 0.014 rad settle threshold plus 12-bit
   * STS3215 quantization margin — or for a reachable IK target the FK tool point beyond
   * max(12 mm, ikErrorM + 6 mm)). Purely encoder/IK-based (never reads hidden rigid-contact flags),
   * so unobservable light contact anchors identically to free space across all sensor profiles while
   * visibly stopped-short poses still anchor on the measured tool point.
   */
  private isArmStoppedShortByEncoders(): boolean {
    if (!this.robot) return false;
    const arm = this.robot.getArmState();
    for (const name of SO101_JOINT_NAMES) {
      const j = arm.joints[name];
      if (Math.abs(j.target - j.actual) > 0.016) return true;
    }
    const tgt = this.lastCommandedTargetRobotLocal;
    if (tgt && arm.ikReachable) {
      const measured = this.worldToRobotBase(this.getArmToolWorldPos(_ikToolWorldScratch));
      const tol = Math.max(0.012, arm.ikErrorM + 0.006);
      if (measured.distanceTo(tgt) > tol) return true;
    }
    return false;
  }

  /**
   * Robot-frame anchor of a relative arm move (`move_arm_delta` / `move_arm_camera_delta`), identical for every
   * sensor profile. While the arm tracks its last reachable IK target on the servo encoders (all joints within
   * 0.016 rad and tool point within settle tolerance), the anchor is that TARGET so repeated/zero deltas never
   * creep and unobservable light contact never shifts `targetPosRobotFrame`. When the encoders show the arm is
   * stopped short, at an unreachable target, or after a joint-space command, the anchor is the measured IK tool point.
   */
  private getDeltaAnchorRobotLocal(): THREE.Vector3 {
    const measured = this.worldToRobotBase(this.getArmToolWorldPos(new THREE.Vector3()));
    const tgt = this.lastCommandedTargetRobotLocal;
    if (!tgt || !this.robot) return measured;
    const arm = this.robot.getArmState();
    if (!arm.ikReachable) return measured;
    return this.isArmStoppedShortByEncoders() ? measured : tgt.clone();
  }

  private getLiveArmTrackingErrorM(): number {
    if (!this.robot) return 0;
    if (this.lastCommandedTargetRobotLocal) {
      // Same point the IK drives and isArmSettled measures (not the closure-dependent grasp-centre estimate)
      const eeLocal = this.worldToRobotBase(this.getArmToolWorldPos(new THREE.Vector3()));
      return eeLocal.distanceTo(this.lastCommandedTargetRobotLocal);
    }
    const arm = this.robot.getArmState();
    let maxRadErr = 0;
    for (const name of SO101_JOINT_NAMES) {
      const j = arm.joints[name];
      const e = Math.abs(j.target - j.actual);
      if (e > maxRadErr) maxRadErr = e;
    }
    return maxRadErr * 0.35;
  }

  private isArmSettled(): boolean {
    if (!this.robot) return true;
    // Only a CONFIRMED rigid stall (in contact with no progress toward the target for >= 0.15 s sim) is final:
    // the arm cannot get any closer, so report settled and end the wait early. Per-frame contact or a
    // per-joint slide around the obstacle is still progress and must be waited for like free motion.
    const rigid = this.robot.peekRigidCollisionState
      ? this.robot.peekRigidCollisionState()
      : this.robot.getRigidCollisionState?.();
    if (rigid?.stalled) {
      return true;
    }
    const arm = this.robot.getArmState();
    for (const name of SO101_JOINT_NAMES) {
      const j = arm.joints[name];
      if (Math.abs(j.target - j.actual) > 0.014 || Math.abs(j.velocity) > 0.12) {
        return false;
      }
    }
    if (this.lastCommandedTargetRobotLocal && arm.ikReachable) {
      // Converged = the IK tool point (closure-independent anatomical pocket) sits on the target. The reported
      // grasp-center estimate blends toward the closed index/thumb tips (up to ~11 mm off the tool point with an
      // empty closed hand), which would keep a converged closed-hand arm "unsettled" for the whole wait.
      const trackErr = this.worldToRobotBase(this.getArmToolWorldPos(_ikToolWorldScratch)).distanceTo(
        this.lastCommandedTargetRobotLocal,
      );
      // Account for tiny static solver residual when target is near workspace edge
      const allowedErr = Math.max(0.010, arm.ikErrorM + 0.006);
      if (trackErr > allowedErr) return false;
    }
    return true;
  }

  private isHandSettled(): boolean {
    if (!this.robot) return true;
    const hand = this.robot.getHandState();
    for (const fn of FINGER_NAMES) {
      const f = hand.fingers[fn];
      if (Math.abs(f.targetFlex - f.flex) > 0.035 || Math.abs(f.targetAbduct - f.abduct) > 0.05) {
        return false;
      }
    }
    return true;
  }

  public setArmJoints(targets: SO101JointTargets): void {
    if (this.traceReplayer.isActive()) return;
    this.lastCommandedTargetRobotLocal = null;
    this.robot?.clearIKTarget();
    this.robot?.setJointTargets(targets);
    this.emitSnapshot(true);
  }

  public moveArmIK(target: IKTarget): { reachable: boolean; errorM: number } {
    if (this.traceReplayer.isActive() || !this.robot) return { reachable: false, errorM: 1 };
    if (target.pitch !== undefined && Number.isFinite(target.pitch)) {
      this.lastCommandedPitch = target.pitch;
    }
    if (target.roll !== undefined && Number.isFinite(target.roll)) {
      this.lastCommandedRoll = target.roll;
    }

    let resolvedTarget: IKTarget = target;
    if (target.frame === 'robot') {
      this.lastCommandedTargetRobotLocal = new THREE.Vector3(target.x, target.y, target.z);
      const w = this.robotBaseToWorld(this.lastCommandedTargetRobotLocal);
      resolvedTarget = {
        ...target,
        x: w.x,
        y: w.y,
        z: w.z,
        frame: 'world',
      };
    } else {
      this.lastCommandedTargetRobotLocal = this.worldToRobotBase(
        new THREE.Vector3(target.x, target.y, target.z),
      );
    }

    const res = this.robot.setIKTarget(resolvedTarget);
    this.emitSnapshot(true);
    return { reachable: res.reachable, errorM: res.errorM };
  }

  /**
   * `move_arm_delta`: identical physical motion for every sensor profile. Anchored purely from encoder/IK state
   * (`getDeltaAnchorRobotLocal`) so unobservable light contact never shifts the commanded target relative to free space.
   * A move longer than 2 cm that starts stopped short or with the arm/palm against a rigid obstacle follows the straight
   * Cartesian line out in <= 1.5 cm waypoints, each IK solve seeded from the live joints (preserving rim-retreat
   * clearance without dragging pads along the rim), stopping at a confirmed stall.
   */
  private async moveArmDeltaContactAware(opts: {
    dx?: number;
    dy?: number;
    dz?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>> {
    const heldShort0 = this.isArmStoppedShortByEncoders();
    const eeLocal = this.getDeltaAnchorRobotLocal();
    const nx = eeLocal.x + (Number.isFinite(opts.dx) ? Number(opts.dx) : 0);
    const ny = Math.max(0.14, eeLocal.y + (Number.isFinite(opts.dy) ? Number(opts.dy) : 0));
    const nz = eeLocal.z + (Number.isFinite(opts.dz) ? Number(opts.dz) : 0);
    const pitch = THREE.MathUtils.clamp(
      this.lastCommandedPitch + (Number.isFinite(opts.dpitch) ? Number(opts.dpitch) : 0),
      -1.35,
      1.15,
    );
    const roll = THREE.MathUtils.clamp(
      this.lastCommandedRoll + (Number.isFinite(opts.droll) ? Number(opts.droll) : 0),
      -Math.PI,
      Math.PI,
    );
    const rc0 = this.getRigidCollisionState();
    const armContact0 =
      (rc0.stalled || rc0.contact) &&
      (!rc0.fingersContact || rc0.contactLink !== rc0.fingerContactLink);
    const pitch0 = this.lastCommandedPitch;
    const roll0 = this.lastCommandedRoll;
    const lineM = Math.hypot(nx - eeLocal.x, ny - eeLocal.y, nz - eeLocal.z);
    let ikRes: { reachable: boolean; errorM: number };
    if ((armContact0 || heldShort0) && lineM > BACKOFF_MIN_LINE_M && opts.waitSettle !== false) {
      const n = Math.ceil(lineM / CONTACT_LINE_WAYPOINT_M);
      ikRes = { reachable: true, errorM: 0 };
      for (let i = 1; i <= n; i++) {
        const f = i / n;
        ikRes = this.moveArmIK({
          x: eeLocal.x + (nx - eeLocal.x) * f,
          y: eeLocal.y + (ny - eeLocal.y) * f,
          z: eeLocal.z + (nz - eeLocal.z) * f,
          pitch: pitch0 + (pitch - pitch0) * f,
          roll: roll0 + (roll - roll0) * f,
          frame: 'robot',
          speed: opts.speed ?? 1.0,
        });
        if (i < n) {
          // Next waypoint once this one is (nearly) reached; stop the line at a genuine stall
          await this.waitSimSettle(
            () => this.getLiveArmTrackingErrorM() < 0.006 || this.getRigidCollisionState().stalled,
            0.6,
            12000,
            0.02,
          );
          if (this.getRigidCollisionState().stalled) break;
        }
      }
    } else {
      ikRes = this.moveArmIK({ x: nx, y: ny, z: nz, pitch, roll, frame: 'robot', speed: opts.speed ?? 1.0 });
    }
    if (opts.waitSettle !== false) {
      await this.waitSimSettle(() => this.isArmSettled(), 2.6, 48000, 0.12);
    }
    this.markAllOpticalCamerasDirty();
    const rigidCol = this.getRigidCollisionState();
    return {
      ok: true,
      reachable: ikRes.reachable,
      ikErrorM: Number(ikRes.errorM.toFixed(4)),
      trackingErrorM: Number(this.getLiveArmTrackingErrorM().toFixed(4)),
      isSettled: this.isArmSettled(),
      blockedByCollision: rigidCol.stalled,
      inRigidContact: rigidCol.contact,
      contactRole: rigidCol.contactRole,
      contactLink: rigidCol.contactLink,
      targetRobotFrame: [Number(nx.toFixed(4)), Number(ny.toFixed(4)), Number(nz.toFixed(4))],
      proprioception: this.getProprioception(),
    };
  }

  /**
   * move_arm_camera_delta: the base engine's single IK move along the wrist camera axes, for every host (anchored like
   * `moveArmDeltaContactAware`; backing off a contact is move_arm_delta's job)
   */
  private async moveArmCameraDeltaContactAware(opts: {
    forward_m?: number;
    right_m?: number;
    up_m?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>> {
    const basis = this.getWorldWristOpticalBasis();
    const eeWorld = this.robotBaseToWorld(this.getDeltaAnchorRobotLocal());
    const fwd = Number.isFinite(opts.forward_m) ? Number(opts.forward_m) : 0;
    const right = Number.isFinite(opts.right_m) ? Number(opts.right_m) : 0;
    const up = Number.isFinite(opts.up_m) ? Number(opts.up_m) : 0;
    const targetWorld = eeWorld
      .clone()
      .addScaledVector(basis.forward, fwd)
      .addScaledVector(basis.right, right)
      .addScaledVector(basis.up, up);
    targetWorld.y = Math.max(0.14, targetWorld.y);
    const pitch = THREE.MathUtils.clamp(
      this.lastCommandedPitch + (Number.isFinite(opts.dpitch) ? Number(opts.dpitch) : 0),
      -1.35,
      1.15,
    );
    const roll = THREE.MathUtils.clamp(
      this.lastCommandedRoll + (Number.isFinite(opts.droll) ? Number(opts.droll) : 0),
      -Math.PI,
      Math.PI,
    );
    const ikRes = this.moveArmIK({
      x: targetWorld.x,
      y: targetWorld.y,
      z: targetWorld.z,
      pitch,
      roll,
      frame: 'world',
      speed: opts.speed ?? 1.0,
    });
    if (opts.waitSettle !== false) {
      await this.waitSimSettle(() => this.isArmSettled(), 2.6, 48000, 0.12);
    }
    this.markAllOpticalCamerasDirty();
    const targetLocal = this.worldToRobotBase(targetWorld);
    const rigidCol = this.getRigidCollisionState();
    return {
      ok: true,
      reachable: ikRes.reachable,
      ikErrorM: Number(ikRes.errorM.toFixed(4)),
      trackingErrorM: Number(this.getLiveArmTrackingErrorM().toFixed(4)),
      isSettled: this.isArmSettled(),
      blockedByCollision: rigidCol.stalled,
      inRigidContact: rigidCol.contact,
      contactRole: rigidCol.contactRole,
      contactLink: rigidCol.contactLink,
      targetRobotFrame: [
        Number(targetLocal.x.toFixed(4)),
        Number(targetLocal.y.toFixed(4)),
        Number(targetLocal.z.toFixed(4)),
      ],
      proprioception: this.getProprioception(),
    };
  }

  public async moveArmDelta(opts: {
    dx?: number;
    dy?: number;
    dz?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>> {
    if (this.traceReplayer.isActive() || !this.robot) {
      return { ok: false, error: 'Robot unavailable or in read-only replay mode' };
    }
    // Wait briefly if arm is still mid-slew so relative delta anchors cleanly to live settled EE pose
    if (!this.isArmSettled()) {
      await this.waitSimSettle(() => this.isArmSettled(), 0.8, 12000, 0.04);
    }
    return this.moveArmDeltaContactAware(opts);
  }

  public async moveArmCameraDelta(opts: {
    forward_m?: number;
    right_m?: number;
    up_m?: number;
    dpitch?: number;
    droll?: number;
    speed?: number;
    waitSettle?: boolean;
  }): Promise<Record<string, unknown>> {
    if (this.traceReplayer.isActive() || !this.robot) {
      return { ok: false, error: 'Robot unavailable or in read-only replay mode' };
    }
    if (!this.isArmSettled()) {
      await this.waitSimSettle(() => this.isArmSettled(), 0.8, 12000, 0.04);
    }
    return this.moveArmCameraDeltaContactAware(opts);
  }

  public setHandFingers(targets: HandFingerTargets): void {
    if (this.traceReplayer.isActive()) return;
    this.robot?.setHandFingers(targets);
    this.emitSnapshot(true);
  }

  public setHandPreset(preset: GraspPreset, closure?: number, compliance?: number): void {
    if (this.traceReplayer.isActive()) return;
    this.robot?.setHandPreset(preset, closure, compliance);
    this.emitSnapshot(true);
  }

  public setWristLed(on: boolean): void {
    if (this.traceReplayer.isActive()) return;
    this.weatherConfig = { ...this.weatherConfig, wristLedOn: on };
    this.robot?.setWristLed(on);
    this.environment?.setWeather({ wristLedOn: on });
    this.markAllOpticalCamerasDirty();
    this.emitSnapshot(true);
  }

  public setPlatformMode(mode: PlatformMode): void {
    this.applyPlatformMode(mode, true);
  }

  /**
   * Quadruped <-> rover switch.
   * - Focus Lab (INT-6): the orchard platform is hidden and physics-disabled, so ONLY the active model is
   *   swapped: no arm remount onto the hidden platform, no bin carrier shift of the catch-tray berries.
   * - Orchard: the switch moves the arm mount (0.405 <-> 0.385 m) and swaps the chassis colliders, so when
   *   `guarded` it is rejected (old platform kept, base held, `getBaseCollisionState().blocked`) if it would
   *   push the arm/hand or the new chassis deeper into a rigid obstacle. reset_session switches unguarded:
   *   resetSim() re-poses the base and arm right after.
   */
  private applyPlatformMode(mode: PlatformMode, guarded: boolean): void {
    if (this.traceReplayer.isActive()) return;
    const platform = this.platform;
    if (platform && this.sceneMode === 'focus') {
      platform.setMode(mode);
      this.emitSnapshot(true);
      return;
    }
    if (platform) {
      platform.getBinMountTransform(this._prevBinPose);
      const prevMode = platform.getMode();
      this.baseGuard.clear();
      if (guarded && prevMode !== mode) {
        // Exact undo: setMode() re-syncs the gait instantly (paw / trot-oscillation state), so restore the full
        // pre-switch motion snapshot instead (the reverted pose must be bit-identical, never deeper)
        let undo: Float64Array | null = null;
        if (platform.createMotionSnapshot && platform.captureMotionState && platform.applyMotionState) {
          if (!this._modeUndoSnap) this._modeUndoSnap = platform.createMotionSnapshot();
          undo = this._modeUndoSnap;
          platform.captureMotionState(undo);
        }
        const kept = this.baseGuard.applyGuardedChange(
          platform,
          () => platform.setMode(mode),
          () => {
            if (undo && platform.applyMotionState) platform.applyMotionState(undo);
            else platform.setMode(prevMode);
          },
          this.simTimeSec,
        );
        if (!kept) this.baseVelRemainingSimSec = null;
      } else {
        platform.setMode(mode);
      }
      platform.getBinMountTransform(this._currBinPose);
      if (this.hasPrevBinPose && this.plants?.applyBinCarrierTransform) {
        this.plants.applyBinCarrierTransform(this._prevBinPose, this._currBinPose, 1 / 60);
      }
      this._prevBinPose.position.copy(this._currBinPose.position);
      this._prevBinPose.quaternion.copy(this._currBinPose.quaternion);
      this.hasPrevBinPose = true;
      if (this.robot) {
        platform.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
        this.robot.setRigidObstacles?.(this.collectRigidObstacles());
      }
    }
    this.markAllOpticalCamerasDirty();
    this.emitSnapshot(true);
  }

  public setBaseVelocity(cmd: Partial<VelocityCommand>, durationMs?: number): void {
    if (this.traceReplayer.isActive()) return;
    // A non-zero motion command releases a rigid-contact hold (every step is re-checked by the guard);
    // a zero-velocity stop keeps the hold and its blockedByCollision report. The rover cannot strafe: a vy-only
    // command does not move it, so it must not release the hold either (it would report "not blocked" after a no-op).
    const canStrafe = this.platform?.getMode() !== 'rover';
    if (
      Math.abs(cmd.vx ?? 0) > 1e-9 ||
      (canStrafe && Math.abs(cmd.vy ?? 0) > 1e-9) ||
      Math.abs(cmd.yawRate ?? 0) > 1e-9
    ) {
      this.baseGuard.release();
    }
    this.platform?.setVelocityCommand(cmd);
    if (durationMs !== undefined && durationMs > 0) {
      this.baseVelRemainingSimSec = durationMs / 1000;
    } else {
      this.baseVelRemainingSimSec = null;
    }
    this.emitSnapshot(true);
  }

  public setBasePose(opts: { bodyHeight?: number; bodyPitch?: number; bodyRoll?: number }): void {
    if (this.traceReplayer.isActive()) return;
    this.lastCommandedTargetRobotLocal = null;
    // Posture change = base motion command: release any contact hold (the posture slew is guarded per step)
    this.baseGuard.release();
    this.platform?.setBodyPose(opts);
    this.emitSnapshot(true);
  }

  // ============================================================================
  // STRICT ZERO-CHEAT Sensor Proprioception (NO oracle berry positions or IDs!)
  // ============================================================================

  public getProprioception(): RobotProprioception {
    const arm = this.robot ? this.robot.getArmState() : makeEmptyArmState();
    const hand = this.robot ? this.robot.getHandState() : makeEmptyHandState();
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const harvest = this.plants
      ? this.plants.getHarvestStats()
      : {
          ripeTotal: 0,
          totalBerries: 0,
          pickedCount: 0,
          binnedCount: 0,
          bruisedCount: 0,
          droppedCount: 0,
          averageQuality: 100,
        };
    const cams = this.cameras ? this.cameras.getAllParams() : this.fallbackCameraParams;

    const eeWorld = new THREE.Vector3(...arm.endEffectorPos);
    const eeLocal = this.worldToRobotBase(eeWorld);

    const basisWorld = this.getWorldWristOpticalBasis();
    const basisOriginLocal = this.worldToRobotBase(basisWorld.origin);
    const basisFwdLocal = this.worldDirToRobotBase(basisWorld.forward);
    const basisRightLocal = this.worldDirToRobotBase(basisWorld.right);
    const basisUpLocal = this.worldDirToRobotBase(basisWorld.up);
    const wristCamAxesRobotFrame: WristOpticalBasis = {
      origin: [
        Number(basisOriginLocal.x.toFixed(4)),
        Number(basisOriginLocal.y.toFixed(4)),
        Number(basisOriginLocal.z.toFixed(4)),
      ],
      forward: [
        Number(basisFwdLocal.x.toFixed(4)),
        Number(basisFwdLocal.y.toFixed(4)),
        Number(basisFwdLocal.z.toFixed(4)),
      ],
      right: [
        Number(basisRightLocal.x.toFixed(4)),
        Number(basisRightLocal.y.toFixed(4)),
        Number(basisRightLocal.z.toFixed(4)),
      ],
      up: [
        Number(basisUpLocal.x.toFixed(4)),
        Number(basisUpLocal.y.toFixed(4)),
        Number(basisUpLocal.z.toFixed(4)),
      ],
    };

    // Realistic Feetech SCS0009 contact/load sensing (never reveals oracle berry IDs)
    const tactile = this.robot?.getTactileGripTelemetry
      ? this.robot.getTactileGripTelemetry()
      : (() => {
          const contacts = FINGER_NAMES.map((fn) => {
            const f = hand.fingers[fn];
            return f.contactForceN > 0.08 || Math.max(f.servoLoads[0], f.servoLoads[1]) > 0.36;
          }) as [boolean, boolean, boolean, boolean];
          const maxLoad = Math.max(
            ...FINGER_NAMES.flatMap((fn) => hand.fingers[fn].servoLoads),
          );
          const oppContact = contacts[3] && (contacts[0] || contacts[1] || contacts[2]);
          return {
            fingerContacts: contacts,
            maxFingerLoad: Number(maxLoad.toFixed(3)),
            isHoldingObject: Boolean(hand.heldBerryId !== null || (oppContact && hand.gripSqueezeForceN > 0.16)),
          };
        })();

    const binDropWorld =
      this.sceneMode === 'focus'
        ? this.focusLab.getCatchTrayDropTargetWorldPos(new THREE.Vector3())
        : this.platform
          ? this.platform.getBinDropTargetWorldPos(new THREE.Vector3())
          : new THREE.Vector3(0, 0.58, 0.145);
    const binDropLocal = this.worldToRobotBase(binDropWorld);

    const r4 = (v: number) => Number(v.toFixed(4));
    const r3 = (v: number) => Number(v.toFixed(3));

    // Exact offset from wrist camera lens center to fingertip grasp pocket in wrist camera axes
    const eeRelToCam = eeWorld.clone().sub(basisWorld.origin);
    const eeOffsetInWristCam = {
      forwardM: r4(eeRelToCam.dot(basisWorld.forward)),
      rightM: r4(eeRelToCam.dot(basisWorld.right)),
      upM: r4(eeRelToCam.dot(basisWorld.up)),
    };

    const targetPosRobotFrame: Vec3Tuple | null = this.lastCommandedTargetRobotLocal
      ? [
          r4(this.lastCommandedTargetRobotLocal.x),
          r4(this.lastCommandedTargetRobotLocal.y),
          r4(this.lastCommandedTargetRobotLocal.z),
        ]
      : null;

    // Simulated $4 VL53L1X center-spot ToF laser rangefinder (0.03..1.50m, ±2mm realistic noise)
    let wristRangefinderM: number | null = null;
    if (this.cameras?.getCenterRangefinderM) {
      const rawRange = this.cameras.getCenterRangefinderM('wrist');
      if (rawRange !== null && Number.isFinite(rawRange) && rawRange >= 0.03 && rawRange <= 1.50) {
        const noisy = THREE.MathUtils.clamp(rawRange + (Math.random() - 0.5) * 0.004, 0.03, 1.50);
        wristRangefinderM = r3(noisy);
      }
    }

    const rigidCol = this.getRigidCollisionState();
    const baseCol = this.baseGuard.getState();

    return {
      simTimeSec: r3(this.simTimeSec),
      timestampMs: Date.now(),
      arm: {
        jointsRad: {
          shoulder_pan: r4(arm.joints.shoulder_pan.actual),
          shoulder_lift: r4(arm.joints.shoulder_lift.actual),
          elbow_flex: r4(arm.joints.elbow_flex.actual),
          wrist_flex: r4(arm.joints.wrist_flex.actual),
          wrist_roll: r4(arm.joints.wrist_roll.actual),
        },
        jointLoads: {
          shoulder_pan: r3(arm.joints.shoulder_pan.load),
          shoulder_lift: r3(arm.joints.shoulder_lift.load),
          elbow_flex: r3(arm.joints.elbow_flex.load),
          wrist_flex: r3(arm.joints.wrist_flex.load),
          wrist_roll: r3(arm.joints.wrist_roll.load),
        },
        eePosRobotFrame: [r4(eeLocal.x), r4(eeLocal.y), r4(eeLocal.z)],
        targetPosRobotFrame,
        trackingErrorM: r4(this.getLiveArmTrackingErrorM()),
        isSettled: this.isArmSettled(),
        eePitchRad: r3(this.lastCommandedPitch),
        eeRollRad: r3(this.lastCommandedRoll),
        wristCamAxesRobotFrame,
        eeOffsetInWristCam,
        ikReachable: arm.ikReachable,
        ikErrorM: r4(arm.ikErrorM),
        wristLedOn: arm.wristLedOn,
        collisionStalled: rigidCol.stalled,
        inRigidContact: rigidCol.contact,
        contactRole: rigidCol.contactRole,
      },
      wristRangefinderM,
      hand: {
        preset: hand.preset,
        compliance: r3(hand.compliance),
        fingers: {
          index: {
            flex: r3(hand.fingers.index.flex),
            abduct: r3(hand.fingers.index.abduct),
            servoLoads: [r3(hand.fingers.index.servoLoads[0]), r3(hand.fingers.index.servoLoads[1])],
            contact: tactile.fingerContacts[0],
          },
          middle: {
            flex: r3(hand.fingers.middle.flex),
            abduct: r3(hand.fingers.middle.abduct),
            servoLoads: [r3(hand.fingers.middle.servoLoads[0]), r3(hand.fingers.middle.servoLoads[1])],
            contact: tactile.fingerContacts[1],
          },
          ring: {
            flex: r3(hand.fingers.ring.flex),
            abduct: r3(hand.fingers.ring.abduct),
            servoLoads: [r3(hand.fingers.ring.servoLoads[0]), r3(hand.fingers.ring.servoLoads[1])],
            contact: tactile.fingerContacts[2],
          },
          thumb: {
            flex: r3(hand.fingers.thumb.flex),
            abduct: r3(hand.fingers.thumb.abduct),
            servoLoads: [r3(hand.fingers.thumb.servoLoads[0]), r3(hand.fingers.thumb.servoLoads[1])],
            contact: tactile.fingerContacts[3],
          },
        },
        fingerContacts: tactile.fingerContacts,
        maxFingerLoad: tactile.maxFingerLoad,
        isHoldingObject: tactile.isHoldingObject,
        gripSqueezeForceN: r3(hand.gripSqueezeForceN),
      },
      base: {
        mode: base.mode,
        odometryPos: [r4(base.position[0]), r4(base.position[1]), r4(base.position[2])],
        yawRad: r4(base.yaw),
        bodyHeightM: r4(base.bodyHeight),
        bodyPitchRad: r4(base.bodyPitch),
        bodyRollRad: r4(base.bodyRoll),
        isMoving: base.isMoving,
        blockedByCollision: baseCol.blocked,
        contactRole: baseCol.contactRole,
      },
      harvestBin: {
        dropTargetRobotFrame: [r4(binDropLocal.x), r4(binDropLocal.y), r4(binDropLocal.z)],
        binnedCount: harvest.binnedCount,
        estimatedBinWeightG: Number((harvest.binnedCount * 4.6).toFixed(1)),
      },
      cameras: {
        wrist: {
          fStop: cams.wrist.fStop,
          focusDistanceM: cams.wrist.focusDistanceM,
          autofocus: cams.wrist.autofocus,
          fovDeg: cams.wrist.fovDeg,
          focalLengthMm: cams.wrist.focalLengthMm,
          exposureEv: cams.wrist.exposureEv,
        },
        mast: {
          fStop: cams.mast.fStop,
          focusDistanceM: cams.mast.focusDistanceM,
          autofocus: cams.mast.autofocus,
          fovDeg: cams.mast.fovDeg,
          focalLengthMm: cams.mast.focalLengthMm,
          exposureEv: cams.mast.exposureEv,
        },
        front: {
          fStop: cams.front.fStop,
          focusDistanceM: cams.front.focusDistanceM,
          autofocus: cams.front.autofocus,
          fovDeg: cams.front.fovDeg,
          focalLengthMm: cams.front.focalLengthMm,
          exposureEv: cams.front.exposureEv,
        },
      },
    };
  }

  // ============================================================================
  // Recording & Read-Only Trace Replay Lifecycle
  // ============================================================================

  private buildKeyframeSampleSource(): KeyframeSampleSource {
    const arm = this.robot ? this.robot.getArmState() : makeEmptyArmState();
    const hand = this.robot ? this.robot.getHandState() : makeEmptyHandState();
    const base = this.platform ? this.platform.getState() : makeEmptyBaseState();
    const harvestStats = this.plants
      ? this.plants.getHarvestStats()
      : {
          ripeTotal: 0,
          totalBerries: 0,
          pickedCount: 0,
          binnedCount: 0,
          bruisedCount: 0,
          droppedCount: 0,
          averageQuality: 100,
        };

    const plantSnapshot: PlantReplaySnapshot = this.plants?.exportReplaySnapshot
      ? this.plants.exportReplaySnapshot()
      : {
          berries: (this.plants ? this.plants.getBerries() : []).map((b) => ({
            id: b.id,
            state: b.state,
            pos: [...b.worldPos] as Vec3Tuple,
            quat: [0, 0, 0, 1],
            bruise: b.bruiseLevel,
          })),
        };

    let platformMotion: Float64Array | null = null;
    if (this.platform?.captureMotionState && this.platform.createMotionSnapshot) {
      if (!this._recMotionSnap) this._recMotionSnap = this.platform.createMotionSnapshot();
      this.platform.captureMotionState(this._recMotionSnap);
      platformMotion = this._recMotionSnap;
    }

    return {
      simTimeSec: this.simTimeSec,
      base,
      arm,
      hand,
      harvestStats,
      plantSnapshot,
      platformMotion,
    };
  }

  public startRecording(): { startedAtMs: number } {
    if (this.traceReplayer.isActive()) {
      this.exitReplayMode();
    }
    const res = this.traceRecorder.start(this.buildKeyframeSampleSource());
    this.emitSnapshot(true);
    return res;
  }

  public drainKeyframes(): TraceKeyframe[] {
    return this.traceRecorder.drain();
  }

  public stopRecording(): { keyframes: TraceKeyframe[]; finalHarvestStats: HarvestStats } {
    const keyframes = this.traceRecorder.stop(this.buildKeyframeSampleSource());
    const finalHarvestStats = this.plants
      ? this.plants.getHarvestStats()
      : {
          ripeTotal: 0,
          totalBerries: 0,
          pickedCount: 0,
          binnedCount: 0,
          bruisedCount: 0,
          droppedCount: 0,
          averageQuality: 100,
        };
    this.emitSnapshot(true);
    return { keyframes, finalHarvestStats };
  }

  private applyReplayKeyframe(kf: TraceKeyframe): void {
    this.replaySimTimeSec = kf.simTimeSec;
    this.replayHarvestStats = kf.harvestStats;

    if (this.platform) {
      // Exact recorded platform state when the trace has it (the replayed arm mount, legs and wheels are then the
      // live ones); older traces re-derive legs/suspension heuristically from the 7 base fields
      if (kf.base.motion && this.platform.applyReplayMotion?.(kf.base.motion)) {
        // posed
      } else if (this.platform.setReplayPose) {
        this.platform.setReplayPose(kf.base);
      } else {
        if (this.platform.getMode() !== kf.base.mode) {
          this.platform.setMode(kf.base.mode);
        }
        this.platform.teleport(kf.base.pos, kf.base.yaw);
        this.platform.setBodyPose({
          bodyHeight: kf.base.bodyHeight,
          bodyPitch: kf.base.bodyPitch,
          bodyRoll: kf.base.bodyRoll,
        });
        this.platform.update(0.0001, kf.simTimeSec);
      }
    }

    if (this.robot) {
      if (this.platform) {
        this.platform.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
      }
      if (this.robot.setReplayPose) {
        this.robot.setReplayPose(kf.armJoints, kf.handFingers, kf.wristLedOn);
      } else {
        this.robot.clearIKTarget();
        this.robot.setJointTargets({
          shoulder_pan: kf.armJoints[0],
          shoulder_lift: kf.armJoints[1],
          elbow_flex: kf.armJoints[2],
          wrist_flex: kf.armJoints[3],
          wrist_roll: kf.armJoints[4],
        });
        const fTargets: HandFingerTargets = {};
        for (let i = 0; i < FINGER_NAMES.length; i++) {
          const fn = FINGER_NAMES[i];
          const f = kf.handFingers[i];
          if (f) fTargets[fn] = { flex: f.flex, abduct: f.abduct };
        }
        this.robot.setHandFingers(fTargets);
        this.robot.setWristLed(kf.wristLedOn);
        // Run several quick steps so fallback joints snap cleanly to keyframe
        for (let s = 0; s < 6; s++) {
          this.robot.update(0.04, kf.simTimeSec);
        }
      }
    }

    if (this.plants?.applyReplaySnapshot) {
      // Ensure posed replay transforms have fresh world matrices before extracting live solid colliders
      this.platform?.group.updateMatrixWorld(true);
      this.robot?.group.updateMatrixWorld(true);
      this.plants.setSolidObstacles?.(this.collectAllSolidColliders());
      this.plants.applyReplaySnapshot({
        berries: kf.berries,
        caneDisplacements: kf.caneDisplacements,
      });
    }
  }

  public enterReplayMode(trace: RecordedTrace): void {
    this.flushSimWaiters();
    if (this.sceneMode === 'focus') {
      this.setSceneMode('orchard');
    }
    this.stopFocusScenario();
    this.stopHarness();
    this.baseGuard.clear();
    if (this.traceRecorder.isRecording()) {
      this.traceRecorder.stop();
    }

    if (!this.savedLiveSession) {
      this.savedLiveSession = {
        weather: { ...this.weatherConfig },
        platformMode: this.platform ? this.platform.getMode() : 'quadruped',
        plantConfig: { ...this.plantConfig },
      };
    }

    // Apply exact trace environment, platform & plant seed before locking read-only replay
    const targetWeather = trace.meta.weatherConfig
      ? { ...trace.meta.weatherConfig }
      : { ...(WEATHER_PRESETS[trace.meta.weatherPreset] ?? WEATHER_PRESETS.golden_hour) };

    this.weatherConfig = targetWeather;
    this.environment?.setWeather(this.weatherConfig);
    if (this.environment) {
      this.environment.update(0.001, 0, this.renderer, this.scene);
    }

    if (this.platform && this.platform.getMode() !== trace.meta.platformMode) {
      this.platform.setMode(trace.meta.platformMode);
    }

    const replayPlantCfg = TraceReplayer.resolvePlantConfigForTrace(trace);
    this.plantConfig = replayPlantCfg;
    this.environment?.setPlantationDensity?.(replayPlantCfg.plantationDensity);
    this.selectedBerryId = null;
    this.robot?.setHeldBerry(null);
    this.plants?.regenerate(replayPlantCfg);
    if (this.environment && this.plants) {
      this.plants.setWetness(this.environment.getWetness());
      this.syncPlantLighting();
    }

    this.traceReplayer.enter(trace);
    const kf0 = this.traceReplayer.sampleCurrentKeyframe();
    if (kf0) {
      this.applyReplayKeyframe(kf0);
    }
    this.renderer.toneMappingExposure = this.computeWeatherExposure();
    this.emitSnapshot(true);
  }

  public exitReplayMode(): void {
    if (!this.traceReplayer.isActive()) return;
    this.traceReplayer.exit();
    this.replayHarvestStats = null;
    this.replaySimTimeSec = 0;

    if (this.savedLiveSession) {
      const saved = this.savedLiveSession;
      this.savedLiveSession = null;
      this.weatherConfig = { ...saved.weather };
      this.plantConfig = { ...saved.plantConfig };
      this.environment?.setWeather(this.weatherConfig);
      this.environment?.setPlantationDensity?.(this.plantConfig.plantationDensity);
      this.platform?.setMode(saved.platformMode);
    }

    this.resetSim();
  }

  public setReplayPlaying(playing: boolean): void {
    this.traceReplayer.setPlaying(playing);
    this.emitSnapshot(true);
  }

  public seekReplay(playheadMs: number): void {
    this.traceReplayer.seek(playheadMs);
    const kf = this.traceReplayer.sampleCurrentKeyframe();
    if (kf) {
      this.applyReplayKeyframe(kf);
    }
    this.emitSnapshot(true);
  }

  public setReplaySpeed(speed: number): void {
    this.traceReplayer.setSpeed(speed);
    this.emitSnapshot(true);
  }

  public setReplayCompressThinkGaps(compress: boolean): void {
    this.traceReplayer.setCompressThinkGaps(compress);
    this.emitSnapshot(true);
  }

  public getReplayState(): ReplayState {
    return this.traceReplayer.getState();
  }

  public getLoadedTrace(): RecordedTrace | null {
    return this.traceReplayer.getTrace();
  }

  public getAllPlatformSpecs(): Record<PlatformMode, PlatformSpecs> {
    return this.platform ? this.platform.getAllPlatformSpecs() : FALLBACK_PLATFORM_SPECS;
  }

  public setWeatherPreset(preset: WeatherPreset): void {
    const cfg = WEATHER_PRESETS[preset];
    if (!cfg) return;
    this.setWeather({ ...cfg });
  }

  public setWeather(config: Partial<WeatherConfig>): void {
    if (this.traceReplayer.isActive()) return;
    this.weatherConfig = { ...this.weatherConfig, ...config };
    this.environment?.setWeather(this.weatherConfig);
    if (typeof config.wristLedOn === 'boolean') {
      this.robot?.setWristLed(config.wristLedOn);
    }
    // Synchronously flush sky, sun, PMREM, wetness & plant light scalar before updating cameras
    if (this.environment) {
      this.environment.update(0.001, this.simTimeSec, this.renderer, this.scene);
      if (this.plants) {
        this.plants.setWetness(this.environment.getWetness());
        this.syncPlantLighting();
      }
    }
    this.renderer.toneMappingExposure = this.computeWeatherExposure();
    this.markAllOpticalCamerasDirty();
    this.emitSnapshot(true);
  }

  public setPostFX(config: Partial<PostFXConfig>): void {
    this.postFx.setConfig(config);
    this.renderer.toneMappingExposure = this.computeWeatherExposure();
    this.emitSnapshot(true);
  }

  public getPostFX(): PostFXConfig {
    return this.postFx.getConfig();
  }

  public setPlantConfig(config: Partial<PlantPhysicsConfig>): void {
    if (this.traceReplayer.isActive()) return;
    const prev = this.plantConfig;
    const nextFoliage =
      config.foliageDensity !== undefined
        ? config.foliageDensity
        : config.leafDensity !== undefined
          ? config.leafDensity
          : prev.foliageDensity;

    const merged: PlantPhysicsConfig = {
      ...prev,
      ...config,
      foliageDensity: THREE.MathUtils.clamp(nextFoliage, 0.5, 2.2),
      leafDensity: THREE.MathUtils.clamp(nextFoliage, 0.5, 2.2),
      plantationDensity: THREE.MathUtils.clamp(
        config.plantationDensity ?? prev.plantationDensity,
        0.5,
        2.5,
      ),
      clusterAbundance: THREE.MathUtils.clamp(
        config.clusterAbundance ?? prev.clusterAbundance,
        0.5,
        2.5,
      ),
      clusterTightness: THREE.MathUtils.clamp(
        config.clusterTightness ?? prev.clusterTightness,
        0.15,
        1.0,
      ),
      ripeRatio: THREE.MathUtils.clamp(config.ripeRatio ?? prev.ripeRatio, 0.2, 0.9),
    };

    const structuralChanged =
      Math.abs(merged.plantationDensity - prev.plantationDensity) > 1e-4 ||
      Math.abs(merged.foliageDensity - prev.foliageDensity) > 1e-4 ||
      Math.abs(merged.clusterAbundance - prev.clusterAbundance) > 1e-4 ||
      Math.abs(merged.clusterTightness - prev.clusterTightness) > 1e-4 ||
      Math.abs(merged.ripeRatio - prev.ripeRatio) > 1e-4 ||
      Boolean(merged.focusMode) !== Boolean(prev.focusMode) ||
      merged.seed !== prev.seed;

    // Clear preset badge if user manually dragged a density slider away from preset
    if (structuralChanged && config.plantationPreset === undefined) {
      merged.plantationPreset = undefined;
    }

    this.plantConfig = merged;

    if (structuralChanged) {
      this.environment?.setPlantationDensity?.(merged.plantationDensity);
      this.selectedBerryId = null;
      this.robot?.setHeldBerry(null);
      this.plants?.regenerate(merged);
      this.syncPlantLighting();
      this.markAllOpticalCamerasDirty();
    } else {
      this.plants?.setConfig(merged);
    }
    this.emitSnapshot(true);
  }

  public setPlantationPreset(preset: PlantationPreset): void {
    const spec = PLANTATION_PRESETS[preset];
    if (!spec) return;
    this.setPlantConfig({
      plantationPreset: preset,
      plantationDensity: spec.plantationDensity,
      foliageDensity: spec.foliageDensity,
      leafDensity: spec.foliageDensity,
      clusterAbundance: spec.clusterAbundance,
      clusterTightness: spec.clusterTightness,
      ripeRatio: spec.ripeRatio,
    });
  }

  public regeneratePlants(seed?: number): void {
    if (this.traceReplayer.isActive()) return;
    const nextSeed = seed ?? Math.floor(Math.random() * 9999) + 1;
    this.plantConfig = { ...this.plantConfig, seed: nextSeed };
    this.selectedBerryId = null;
    this.robot?.setHeldBerry(null);
    this.plants?.regenerate(this.plantConfig);
    this.syncPlantLighting();
    this.markAllOpticalCamerasDirty();
    this.emitSnapshot(true);
  }

  public selectBerryAtNDC(ndcX: number, ndcY: number): BerryInfo | null {
    if (!this.plants) return null;
    const berries = this.plants.getBerries();
    this._ndcVec.set(ndcX, ndcY);
    this.mainCamera.updateMatrixWorld();
    this._raycaster.setFromCamera(this._ndcVec, this.mainCamera);
    const ray = this._raycaster.ray;

    let best: BerryInfo | null = null;
    let bestScore = Infinity;
    const scoreAt = (worldPos: Vec3Tuple): number => {
      this._berryVec.set(worldPos[0], worldPos[1], worldPos[2]);
      this._projVec.copy(this._berryVec).project(this.mainCamera);
      if (this._projVec.z < -1 || this._projVec.z > 1) return Infinity;
      const screenDist = Math.hypot(this._projVec.x - ndcX, this._projVec.y - ndcY);
      const rayDist = ray.distanceToPoint(this._berryVec);
      if (screenDist > 0.062 && rayDist > 0.032) return Infinity;
      const camDist = this.mainCamera.position.distanceTo(this._berryVec);
      return screenDist * 1.6 + rayDist * 6.0 + camDist * 0.015;
    };

    for (let i = 0; i < berries.length; i++) {
      const b = berries[i];
      if (b.state !== 'attached' && b.state !== 'falling' && b.state !== 'dropped') continue;
      const score = scoreAt(b.worldPos);
      if (score < bestScore) {
        bestScore = score;
        best = b;
      }
    }
    // The cluster berries are real berries too: the clicked one is promoted to a full fruit (pickable, inspectable)
    let bestCluster: string | null = null;
    const clusters = this.traceReplayer.isActive() ? [] : (this.plants.getUnpromotedClusterBerries?.() ?? []);
    for (let i = 0; i < clusters.length; i++) {
      const score = scoreAt(clusters[i].worldPos);
      if (score < bestScore) {
        bestScore = score;
        bestCluster = clusters[i].id;
      }
    }
    if (bestCluster && this.promoteClusterBerry(bestCluster)) {
      best = this.plants.getBerryById(bestCluster) ?? best;
    }

    this.selectedBerryId = best ? best.id : null;
    this.emitSnapshot(true);
    return best;
  }

  /** Makes a targeted cluster berry (`bush_<b>_c<k>`) a full interactive berry; true when it is one afterwards */
  public promoteClusterBerry(berryId: string): boolean {
    if (!this.plants || this.traceReplayer.isActive()) return false;
    if (this.plants.getBerryById(berryId)) return true;
    const ok = this.plants.promoteClusterBerry?.(berryId) ?? false;
    if (ok) this.emitSnapshot(true);
    return ok;
  }

  public getSelectedBerryId(): string | null {
    return this.selectedBerryId;
  }

  public setSelectedBerryId(berryId: string | null): void {
    this.selectedBerryId = berryId;
    this.emitSnapshot(true);
  }

  public projectWorldToScreen(worldPos: Vec3Tuple): { x: number; y: number; visible: boolean } {
    this._projVec.set(worldPos[0], worldPos[1], worldPos[2]).project(this.mainCamera);
    const rect = this.renderer.domElement.getBoundingClientRect();
    const visible =
      this._projVec.z >= -1 &&
      this._projVec.z <= 1 &&
      this._projVec.x >= -1.05 &&
      this._projVec.x <= 1.05 &&
      this._projVec.y >= -1.05 &&
      this._projVec.y <= 1.05;
    return {
      x: (this._projVec.x * 0.5 + 0.5) * rect.width,
      y: (-this._projVec.y * 0.5 + 0.5) * rect.height,
      visible,
    };
  }

  public async pickBerryById(berryId: string): Promise<void> {
    if (this.traceReplayer.isActive()) return;
    this.selectedBerryId = berryId;
    this.emitSnapshot(true);
    if (this.harnessCallbacks?.pickBerryById) {
      await this.harnessCallbacks.pickBerryById(berryId);
      return;
    }
    this.promoteClusterBerry(berryId);
    const berry = this.plants?.getBerryById(berryId);
    if (berry) {
      this.moveArmIK({
        x: berry.worldPos[0] - 0.06,
        y: berry.worldPos[1] + 0.01,
        z: berry.worldPos[2],
        pitch: 0.04,
        frame: 'world',
        speed: 1.0,
      });
    }
  }

  /**
   * Applies optics to one camera. Out-of-range values are clamped to OPTICAL_PARAM_LIMITS; the clamps are returned
   * (set_camera_optics reports them as warnings with the applied value instead of clamping silently).
   */
  public setCameraParams(id: OpticalCameraId, params: Partial<OpticalParams>): OpticalParamAdjustment[] {
    const { request, adjustments } = clampOpticalRequest(params);
    this.fallbackCameraParams[id] = { ...this.fallbackCameraParams[id], ...request };
    this.cameras?.setParams(id, request);
    this.syncAndRenderOpticalCameras(id);
    this.emitSnapshot(true);
    return adjustments;
  }

  public captureCamera(
    id: OpticalCameraId,
    format: 'image/jpeg' | 'image/png' = 'image/jpeg',
    includeDepth = false,
    depthMinVfovDeg?: number,
  ): CameraCaptureResult {
    if (this.cameras) {
      this.syncAndRenderOpticalCameras(id);
      const res = this.cameras.captureCameraBase64(id, format, 0.86);
      if (includeDepth && this.cameras.captureCameraDepthBase64) {
        const depthRes = this.cameras.captureCameraDepthBase64(id, depthMinVfovDeg);
        return { ...res, depthDataUrl: depthRes.depthDataUrl, depthVfovDeg: depthRes.vfovDeg };
      }
      return res;
    }
    // Fallback capture from main canvas if camera rig not loaded yet
    return {
      id,
      dataUrl: this.renderer.domElement.toDataURL(format, 0.8),
      width: this.renderer.domElement.width,
      height: this.renderer.domElement.height,
      timestampMs: Date.now(),
      effectiveFocusM: this.fallbackCameraParams[id].focusDistanceM,
    };
  }

  public captureCameraDepth(
    id: OpticalCameraId,
  ): { id: OpticalCameraId; depthDataUrl: string; width: number; height: number; near: number; far: number } | null {
    if (!this.cameras?.captureCameraDepthBase64) return null;
    this.syncAndRenderOpticalCameras(id);
    return this.cameras.captureCameraDepthBase64(id);
  }

  public captureAllCameras(
    ids: OpticalCameraId[] = [...OPTICAL_CAMERA_IDS],
    includeDepth = false,
  ): Record<string, CameraCaptureResult> {
    const out: Record<string, CameraCaptureResult> = {};
    for (const id of ids) {
      out[id] = this.captureCamera(id, 'image/jpeg', includeDepth);
    }
    return out;
  }

  public blitCameraToCanvas(id: OpticalCameraId, canvas: HTMLCanvasElement): void {
    if (!this.cameras) return;
    this.cameras.blitToCanvas(id, canvas);
  }

  /**
   * Park SO-101 arm + Amazing Hand instantaneously at a clean retracted Focus Lab ready pose
   * (~12 cm clear of Cluster 0's front king berry) so Frame 0 has 0 pads touching any berry
   * and ZERO initial pedicel disturbance.
   */
  private parkArmForFocusLab(): void {
    if (!this.robot) return;
    this.focusLab.getArmMountTransform(this._armPose);
    this.robot.setBaseMountTransform(this._armPose);
    this.robot.reset();
    this.robot.setWristLed(false);
    this.robot.setExternalFingerContacts?.(
      [0, 0, 0, 0],
      false,
      [false, false, false, false],
      [0, 0, 0, 0],
    );

    const parkTarget: IKTarget = {
      frame: 'world',
      x: 0.185,
      y: 0.585,
      z: -0.05,
      pitch: 0.04,
      roll: 0.0,
      speed: 2.0,
    };
    const ik = this.robot.setIKTarget(parkTarget);
    if (this.robot.setReplayPose) {
      const hand = this.robot.getHandState();
      const openFingers = FINGER_NAMES.map((fn) => ({
        flex: hand.fingers[fn].flex,
        abduct: hand.fingers[fn].abduct,
      }));
      this.robot.setReplayPose(
        [
          ik.solution.shoulder_pan,
          ik.solution.shoulder_lift,
          ik.solution.elbow_flex,
          ik.solution.wrist_flex,
          ik.solution.wrist_roll,
        ],
        openFingers,
        false,
      );
    }
    this.robot.setIKTarget(parkTarget);
    this.robot.setHandPreset('open', 0.08, 0.88);
    this.robot.setRigidObstacles?.(this.collectRigidObstacles());
    this.robot.update(1 / 60, this.simTimeSec);
    this.lastCommandedTargetRobotLocal = new THREE.Vector3(
      parkTarget.x,
      parkTarget.y,
      parkTarget.z,
    );
    this.lastCommandedPitch = 0.04;
    this.lastCommandedRoll = 0.0;
  }

  public getFingerContactFeedback(): FingerContactFeedback | null {
    return this.lastFingerFeedback;
  }

  public setSceneMode(mode: SceneMode): void {
    if (mode === 'focus' && this.traceReplayer.isActive()) {
      this.exitReplayMode();
    }
    this.stopFocusScenario();
    this.stopHarness();

    const wasFocus = this.sceneMode === 'focus';
    const nextFocus = mode === 'focus';
    this.sceneMode = mode;
    this.baseVelRemainingSimSec = null;
    this.baseGuard.clear();
    this.selectedBerryId = null;
    this.hasPrevBinPose = false;
    this.lastCommandedTargetRobotLocal = null;
    this.lastCommandedPitch = 0.04;
    this.lastCommandedRoll = 0.0;
    this.lastFingerFeedback = null;

    if (nextFocus) {
      if (this.savedOrchardPostFxEnabled === null) {
        this.savedOrchardPostFxEnabled = this.postFx.getConfig().enabled;
      }
      this.postFx.setConfig({ enabled: false });

      if (!this.savedOrchardPlantConfig) {
        this.savedOrchardPlantConfig = { ...this.plantConfig, focusMode: false };
      }

      if (this.environment) {
        this.environment.group.visible = false;
        this.environment.setPhysicsEnabled?.(false);
      }
      if (this.platform) {
        this.platform.group.visible = false;
        this.platform.setPhysicsEnabled?.(false);
      }
      this.focusLab.setActive(true, this.renderer, this.scene);

      this.parkArmForFocusLab();

      this.plantConfig = { ...this.plantConfig, focusMode: true };
      this.plants?.setFocusMode?.(true);
      this.plants?.regenerate(this.plantConfig);
      this.plants?.setWetness(0);
      this.syncPlantLighting();

      this.controls.minDistance = 0.08;
      this.setViewportCamera('focus_lab');
      this.renderer.toneMappingExposure = 1.15;
    } else if (wasFocus || this.focusLab.isActive()) {
      this.focusLab.setActive(false, this.renderer, this.scene);
      if (this.environment) {
        this.environment.group.visible = true;
        this.environment.setPhysicsEnabled?.(true);
      }
      if (this.platform) {
        this.platform.group.visible = true;
        this.platform.setPhysicsEnabled?.(true);
      }

      if (this.savedOrchardPostFxEnabled !== null) {
        this.postFx.setConfig({ enabled: this.savedOrchardPostFxEnabled });
        this.savedOrchardPostFxEnabled = null;
      }
      if (this.savedOrchardPlantConfig) {
        this.plantConfig = { ...this.savedOrchardPlantConfig, focusMode: false };
        this.savedOrchardPlantConfig = null;
      } else {
        this.plantConfig = { ...this.plantConfig, focusMode: false };
      }

      if (this.environment) {
        this.environment.setWeather(this.weatherConfig);
        this.environment.setPlantationDensity?.(this.plantConfig.plantationDensity);
        this.environment.update(0.001, this.simTimeSec, this.renderer, this.scene);
      }

      this.platform?.reset();
      if (this.platform && this.robot) {
        this.platform.getArmMountTransform(this._armPose);
        this.robot.setBaseMountTransform(this._armPose);
        this.robot.reset();
        this.robot.setWristLed(this.weatherConfig.wristLedOn);
        this.robot.setExternalFingerContacts?.(
          [0, 0, 0, 0],
          false,
          [false, false, false, false],
          [0, 0, 0, 0],
        );
        this.robot.setRigidObstacles?.(this.collectRigidObstacles());
      }

      this.plants?.setFocusMode?.(false);
      this.plants?.regenerate(this.plantConfig);
      if (this.environment && this.plants) {
        this.plants.setWetness(this.environment.getWetness());
        this.syncPlantLighting();
      }

      this.controls.minDistance = 0.15;
      this.setViewportCamera('hero');
      this.renderer.toneMappingExposure = this.computeWeatherExposure();
      this.markAllOpticalCamerasDirty();
    }

    if (this.physicsDebug && this.plants) {
      this.focusLab.updateDebugOverlay(
        this.collectDebugColliders(),
        this.plants.getBerries(),
        this.lastFingerFeedback,
      );
    }

    this.emitSnapshot(true);
  }

  public setPhysicsDebug(enabled: boolean): void {
    this.physicsDebug = enabled;
    this.focusLab.setDebugVisible(enabled);
    if (enabled && this.plants) {
      this.focusLab.updateDebugOverlay(
        this.collectDebugColliders(),
        this.plants.getBerries(),
        this.lastFingerFeedback,
      );
    }
    this.emitSnapshot(true);
  }

  public stopFocusScenario(): void {
    this.focusScenarioRunId++;
    if (this.focusScenarioRunning !== null) {
      this.focusScenarioRunning = null;
      this.emitSnapshot(true);
    }
  }

  private waitSimDuration(simSec: number, isCancelled: () => boolean): Promise<void> {
    if (isCancelled()) return Promise.resolve();
    // Ends on the exact step the duration elapses (or when cancelled), like waitSimSettle
    return this.addSimWaiter(isCancelled, 0, simSec, Math.max(15000, simSec * 22000));
  }

  public async runFocusScenario(id: FocusScenarioId): Promise<void> {
    if (this.disposed) return;
    if (this.paused) {
      this.paused = false;
    }
    if (this.sceneMode !== 'focus') {
      this.setSceneMode('focus');
    }
    const myRunId = ++this.focusScenarioRunId;
    this.focusScenarioRunning = id;
    this.emitSnapshot(true);

    const isCancelled = () =>
      this.disposed || this.focusScenarioRunId !== myRunId || this.sceneMode !== 'focus';

    try {
      await executeFocusScenario(
        id,
        {
          getBerries: () => (this.plants ? this.plants.getBerries() : []),
          getBerryById: (berryId) => this.plants?.getBerryById(berryId),
          getHandState: () => (this.robot ? this.robot.getHandState() : makeEmptyHandState()),
          getCatchTrayDropTarget: () => {
            const v = this.focusLab.getCatchTrayDropTargetWorldPos(new THREE.Vector3());
            return [v.x, v.y, v.z];
          },
          moveArmIK: (target) => this.moveArmIK(target),
          setHandPreset: (preset, closure, compliance) =>
            this.setHandPreset(preset, closure, compliance),
          setHandFingers: (targets) => this.setHandFingers(targets),
          isArmSettled: () => this.isArmSettled(),
          isHandSettled: () => this.isHandSettled(),
          waitSimSettle: (checkDone, maxSimSec, maxWallMs, minSimSec) =>
            this.waitSimSettle(checkDone, maxSimSec, maxWallMs, minSimSec),
          waitSimDuration: (simSec, cancelFn) => this.waitSimDuration(simSec, cancelFn),
        },
        isCancelled,
      );
    } finally {
      if (this.focusScenarioRunId === myRunId) {
        this.focusScenarioRunning = null;
        this.emitSnapshot(true);
      }
    }
  }

  public setViewportCamera(presetOrPose: ViewportCameraPreset | ViewportCameraPose): void {
    const pose =
      typeof presetOrPose === 'string' ? VIEWPORT_PRESETS[presetOrPose] : presetOrPose;
    if (!pose) return;
    this.mainCamera.position.set(...pose.position);
    this.controls.target.set(...pose.target);
    this.controls.update();
    // Snap PostFX focus distance immediately to the new focal subject
    this.smoothedFocusDist = THREE.MathUtils.clamp(
      this.mainCamera.position.distanceTo(this.controls.target),
      0.22,
      6.0,
    );
  }

  public setPaused(paused: boolean): void {
    this.paused = paused;
    this.emitSnapshot(true);
  }

  public resetSim(): void {
    this.stopFocusScenario();
    this.stopHarness();
    this.baseVelRemainingSimSec = null;
    this.baseGuard.clear();
    this.selectedBerryId = null;
    this.hasPrevBinPose = false;
    this.lastCommandedTargetRobotLocal = null;
    this.lastCommandedPitch = 0.04;
    this.lastCommandedRoll = 0.0;
    this.lastFingerFeedback = null;

    if (this.sceneMode === 'focus') {
      this.parkArmForFocusLab();
      this.plants?.regenerate({ ...this.plantConfig, focusMode: true });
      this.plants?.setWetness(0);
      this.syncPlantLighting();
      this.setViewportCamera('focus_lab');
      if (this.physicsDebug && this.plants) {
        this.focusLab.updateDebugOverlay(
          this.collectDebugColliders(),
          this.plants.getBerries(),
          null,
        );
      }
      this.emitSnapshot(true);
      return;
    }

    this.platform?.reset();
    if (this.platform && this.robot) {
      this.platform.getArmMountTransform(this._armPose);
      this.robot.setBaseMountTransform(this._armPose);
    }
    this.robot?.reset();
    this.robot?.setExternalFingerContacts?.(
      [0, 0, 0, 0],
      false,
      [false, false, false, false],
      [0, 0, 0, 0],
    );
    this.robot?.setRigidObstacles?.(this.collectRigidObstacles());
    this.plants?.regenerate(this.plantConfig);
    this.syncPlantLighting();
    this.setViewportCamera('hero');
    this.markAllOpticalCamerasDirty();
    this.emitSnapshot(true);
  }

  public setHarnessCallbacks(callbacks: {
    runDemo: (targetPickCount?: number) => Promise<void>;
    pickBerryById?: (berryId: string) => Promise<void>;
    stop: () => void;
    getStatus: () => HarnessStatus;
    getTrace: () => HarnessTraceEntry[];
  }): void {
    this.harnessCallbacks = callbacks;
    queueMicrotask(() => {
      if (!this.disposed) this.emitSnapshot(true);
    });
  }

  public getHarnessStatus(): HarnessStatus {
    return (
      this.harnessCallbacks?.getStatus() ?? {
        running: false,
        mode: 'idle',
        stepCount: 0,
        lastError: null,
        statusText: 'Ready',
      }
    );
  }

  public getHarnessTrace(): HarnessTraceEntry[] {
    return this.harnessCallbacks?.getTrace() ?? [];
  }

  public async runAutonomousDemo(targetPickCount?: number): Promise<void> {
    if (this.traceReplayer.isActive()) return;
    if (!this.harnessCallbacks) {
      throw new Error('Autonomous demo harness not attached yet');
    }
    await this.harnessCallbacks.runDemo(targetPickCount);
  }

  public stopHarness(): void {
    this.harnessCallbacks?.stop();
    this.emitSnapshot(true);
  }

  public async executeCommand(cmd: SimCommand): Promise<Record<string, unknown>> {
    const p = (cmd.payload ?? {}) as Record<string, unknown>;
    switch (cmd.type) {
      case 'capture_cameras': {
        const requested = Array.isArray(p.cameras)
          ? (p.cameras as OpticalCameraId[])
          : [...OPTICAL_CAMERA_IDS];
        const includeDepth = Boolean(p.includeDepth);
        const fmt = p.format === 'image/png' || p.format === 'png' ? 'image/png' : 'image/jpeg';
        const depthMinVfovDeg = Number.isFinite(Number(p.depthMinVfovDeg)) ? Number(p.depthMinVfovDeg) : undefined;
        const captures: Record<string, CameraCaptureResult> = {};
        for (const id of requested) {
          captures[id] = this.captureCamera(id, fmt, includeDepth, depthMinVfovDeg);
        }
        return {
          cameras: captures,
          proprioception: this.getProprioception(),
          telemetry: {
            arm: this.getState().arm,
            hand: this.getState().hand,
            base: this.getState().base,
            harvest: this.getState().harvest,
          },
        };
      }
      case 'move_arm_ik': {
        const res = this.moveArmIK({
          x: Number(p.x ?? 0.25),
          y: Number(p.y ?? 0.6),
          z: Number(p.z ?? -0.1),
          pitch: p.pitch !== undefined ? Number(p.pitch) : undefined,
          roll: p.roll !== undefined ? Number(p.roll) : undefined,
          frame: p.frame === 'robot' ? 'robot' : 'world',
          speed: p.speed !== undefined ? Number(p.speed) : undefined,
        });
        if (p.waitSettle === true) {
          await this.waitSimSettle(() => this.isArmSettled(), 2.8, 52000, 0.12);
          this.markAllOpticalCamerasDirty();
        }
        const rigidCol = this.getRigidCollisionState();
        return {
          ...res,
          trackingErrorM: Number(this.getLiveArmTrackingErrorM().toFixed(4)),
          isSettled: this.isArmSettled(),
          blockedByCollision: rigidCol.stalled,
          inRigidContact: rigidCol.contact,
          contactRole: rigidCol.contactRole,
          contactLink: rigidCol.contactLink,
          endEffectorPos: this.getState().arm.endEffectorPos,
          proprioception: this.getProprioception(),
        };
      }
      case 'move_arm_delta': {
        return await this.moveArmDelta({
          dx: p.dx !== undefined ? Number(p.dx) : undefined,
          dy: p.dy !== undefined ? Number(p.dy) : undefined,
          dz: p.dz !== undefined ? Number(p.dz) : undefined,
          dpitch: p.dpitch !== undefined ? Number(p.dpitch) : undefined,
          droll: p.droll !== undefined ? Number(p.droll) : undefined,
          speed: p.speed !== undefined ? Number(p.speed) : undefined,
          waitSettle: p.waitSettle !== false,
        });
      }
      case 'move_arm_camera_delta': {
        return await this.moveArmCameraDelta({
          forward_m: p.forward_m !== undefined ? Number(p.forward_m) : undefined,
          right_m: p.right_m !== undefined ? Number(p.right_m) : undefined,
          up_m: p.up_m !== undefined ? Number(p.up_m) : undefined,
          dpitch: p.dpitch !== undefined ? Number(p.dpitch) : undefined,
          droll: p.droll !== undefined ? Number(p.droll) : undefined,
          speed: p.speed !== undefined ? Number(p.speed) : undefined,
          waitSettle: p.waitSettle !== false,
        });
      }
      case 'set_arm_joints': {
        const targets: SO101JointTargets = {};
        for (const name of SO101_JOINT_NAMES) {
          if (typeof p[name] === 'number') {
            targets[name as SO101JointName] = p[name] as number;
          }
        }
        this.setArmJoints(targets);
        if (p.waitSettle === true) {
          await this.waitSimSettle(() => this.isArmSettled(), 2.6, 48000, 0.1);
          this.markAllOpticalCamerasDirty();
        }
        const rigidCol = this.getRigidCollisionState();
        return {
          joints: this.getState().arm.joints,
          isSettled: this.isArmSettled(),
          blockedByCollision: rigidCol.stalled,
          inRigidContact: rigidCol.contact,
          contactRole: rigidCol.contactRole,
          contactLink: rigidCol.contactLink,
          proprioception: this.getProprioception(),
        };
      }
      case 'set_hand_fingers': {
        const wasHolding =
          this.getState().hand.heldBerryId !== null || this.getProprioception().hand.isHoldingObject;
        const prevBinned = this.getState().harvest.binnedCount;
        const targets: HandFingerTargets = {};
        let flexSum = 0;
        let flexCnt = 0;
        for (const f of FINGER_NAMES) {
          const val = p[f];
          if (typeof val === 'number') {
            targets[f as FingerName] = { flex: val };
            flexSum += val;
            flexCnt++;
          } else if (val && typeof val === 'object') {
            const obj = val as { flex?: number; abduct?: number; compliance?: number };
            targets[f as FingerName] = obj;
            if (typeof obj.flex === 'number') {
              flexSum += obj.flex;
              flexCnt++;
            }
          }
        }
        if (typeof p.compliance === 'number') {
          targets.compliance = p.compliance;
        }
        this.setHandFingers(targets);
        const opening = flexCnt > 0 && flexSum / flexCnt < 0.25;
        if (p.waitSettle === true) {
          if (opening && wasHolding) {
            await this.waitSimSettle(
              () => this.getState().harvest.binnedCount > prevBinned,
              1.15,
              30000,
              0.65,
            );
          } else {
            await this.waitSimSettle(() => this.isHandSettled(), 0.7, 16000, 0.18);
          }
          this.markAllOpticalCamerasDirty();
        }
        return {
          hand: this.getState().hand,
          ...this.getHandRigidContactReport(),
          proprioception: this.getProprioception(),
        };
      }
      case 'hand_grasp_preset': {
        const wasHolding =
          this.getState().hand.heldBerryId !== null || this.getProprioception().hand.isHoldingObject;
        const prevBinned = this.getState().harvest.binnedCount;
        const preset = (p.preset as GraspPreset) ?? 'open';
        const closure = typeof p.closure === 'number' ? p.closure : undefined;
        const compliance = typeof p.compliance === 'number' ? p.compliance : undefined;
        this.setHandPreset(preset, closure, compliance);
        if (p.waitSettle === true) {
          const isOpening = preset === 'open' || preset === 'spread';
          if (isOpening && wasHolding) {
            // Wait >= 0.65s sim time (up to 1.25s) so released berry lands on EVA foam & registers binnedCount immediately
            await this.waitSimSettle(
              () => this.getState().harvest.binnedCount > prevBinned,
              1.25,
              32000,
              0.65,
            );
          } else if (isOpening) {
            await this.waitSimSettle(() => this.isHandSettled(), 0.75, 18000, 0.35);
          } else {
            await this.waitSimSettle(() => this.isHandSettled(), 0.75, 18000, 0.25);
          }
          this.markAllOpticalCamerasDirty();
        }
        return {
          hand: this.getState().hand,
          ...this.getHandRigidContactReport(),
          proprioception: this.getProprioception(),
        };
      }
      case 'move_base': {
        if (
          typeof p.bodyHeight === 'number' ||
          typeof p.bodyPitch === 'number' ||
          typeof p.bodyRoll === 'number'
        ) {
          this.setBasePose({
            bodyHeight: typeof p.bodyHeight === 'number' ? p.bodyHeight : undefined,
            bodyPitch: typeof p.bodyPitch === 'number' ? p.bodyPitch : undefined,
            bodyRoll: typeof p.bodyRoll === 'number' ? p.bodyRoll : undefined,
          });
        }
        const vx = typeof p.vx === 'number' ? p.vx : 0;
        const vy = typeof p.vy === 'number' ? p.vy : 0;
        const yawRate = typeof p.yawRate === 'number' ? p.yawRate : 0;
        const durationMs = typeof p.durationMs === 'number' ? p.durationMs : 600;
        this.setBaseVelocity({ vx, vy, yawRate }, durationMs);
        if (p.waitSettle === true) {
          // A posture change (bodyHeight / bodyPitch / bodyRoll) follows a bounded-jerk profile: wait for it too
          const postureEtaSec = this.platform?.getPostureSettleEtaSec?.() ?? 0;
          const waitSec = Math.max(0.2, durationMs / 1000 + 0.25, postureEtaSec + 0.25);
          const minMoveSec = Math.max(0.15, durationMs / 1000);
          const startSim = this.simTimeSec;
          if (p.fixedWait === true) {
            // Host without a bump sensor (hardware-realistic profiles): the base controller drives for the commanded
            // duration whether or not the platform is held at a contact, so the reply always takes the same sim time
            // (ending the wait at a block made the reply time reveal it, review)
            await this.waitSimSettle(() => false, waitSec, 30000, waitSec);
          } else {
            // A rigid-contact stop ends the wait at once: the base now holds at the contact
            await this.waitSimSettle(
              () =>
                this.baseGuard.isBlocked() ||
                (this.simTimeSec - startSim >= minMoveSec &&
                  this.baseVelRemainingSimSec === null &&
                  !(this.platform?.getState().isMoving ?? false) &&
                  (this.platform?.getPostureSettleEtaSec?.() ?? 0) === 0),
              waitSec,
              30000,
              0.05,
            );
          }
          this.markAllOpticalCamerasDirty();
        }
        const baseCol = this.baseGuard.getState();
        const roverVyIgnored = this.platform?.getMode() === 'rover' && Math.abs(vy) > 1e-9;
        return {
          base: this.getState().base,
          blockedByCollision: baseCol.blocked,
          contactRole: baseCol.contactRole,
          contactLink: baseCol.contactLink,
          ...(roverVyIgnored ? { note: 'vy ignored: the rover cannot strafe (use yawRate + vx)' } : {}),
          proprioception: this.getProprioception(),
        };
      }
      case 'set_platform_mode': {
        const requested: PlatformMode = p.mode === 'rover' ? 'rover' : 'quadruped';
        this.setPlatformMode(requested);
        const baseCol = this.baseGuard.getState();
        return {
          // Actual mode: a switch that would push the arm/chassis into a rigid obstacle is rejected
          mode: this.platform ? this.platform.getMode() : requested,
          blockedByCollision: baseCol.blocked,
          contactRole: baseCol.contactRole,
          contactLink: baseCol.contactLink,
        };
      }
      case 'set_wrist_led': {
        const on = Boolean(p.on);
        this.setWristLed(on);
        return { wristLedOn: on, proprioception: this.getProprioception() };
      }
      case 'set_weather': {
        if (typeof p.preset === 'string' && p.preset in WEATHER_PRESETS) {
          this.setWeatherPreset(p.preset as WeatherPreset);
        } else {
          this.setWeather(p as Partial<WeatherConfig>);
        }
        return { weather: this.getState().weather };
      }
      case 'set_post_fx': {
        this.setPostFX(p as Partial<PostFXConfig>);
        return { postFx: this.getPostFX() };
      }
      case 'set_camera_params':
      case 'set_camera_optics': {
        const id = (p.camera ?? p.cameraId ?? p.id ?? 'wrist') as OpticalCameraId;
        const params = (p.params ?? p) as Partial<OpticalParams>;
        const adjustments = this.setCameraParams(id, params);
        const applied = this.getState().cameras[id];
        const warnings: string[] = adjustments.map((a) => {
          const unit = a.param === 'focalLengthMm' ? ' mm' : a.param === 'fovDeg' ? ' deg' : a.param === 'focusDistanceM' ? ' m' : '';
          const fov = a.param === 'focalLengthMm' ? ` (vertical FOV ${applied.fovDeg} deg)` : '';
          return `${a.param} ${a.requested}${unit} is outside the valid range ${a.min}..${a.max}${unit}: clamped to ${a.applied}${unit}${fov}`;
        });
        if (typeof params.focusDistanceM === 'number' && Number.isFinite(params.focusDistanceM) && applied.autofocus) {
          // (With autofocus on, the reported focusDistanceM is the autofocus result, not the stored manual value)
          const stored =
            adjustments.find((a) => a.param === 'focusDistanceM')?.applied ?? Number(params.focusDistanceM);
          warnings.push(
            `autofocus is on: the manual focusDistanceM ${stored} m is stored but not used until autofocus is false ` +
              `(autofocus searches ${id === 'wrist' ? '0.10..0.55' : '0.07..6.0'} m; optics.focusDistanceM shows the autofocus result)`,
          );
        }
        return {
          camera: applied,
          applied: {
            focalLengthMm: applied.focalLengthMm,
            fovDeg: applied.fovDeg,
            fStop: applied.fStop,
            focusDistanceM: applied.focusDistanceM,
            autofocus: applied.autofocus,
            exposureEv: applied.exposureEv,
          },
          ...(adjustments.length > 0 ? { clamped: adjustments } : {}),
          warnings,
          proprioception: this.getProprioception(),
        };
      }
      case 'set_plant_config': {
        const presetCandidate = (p.preset ?? p.plantationPreset) as string | undefined;
        if (presetCandidate && presetCandidate in PLANTATION_PRESETS) {
          this.setPlantationPreset(presetCandidate as PlantationPreset);
        } else {
          this.setPlantConfig(p as Partial<PlantPhysicsConfig>);
        }
        return {
          plantConfig: this.getState().plantConfig,
          plantStats: this.getState().plantStats,
          harvest: this.getState().harvest,
        };
      }
      case 'regenerate_plants': {
        this.regeneratePlants(typeof p.seed === 'number' ? p.seed : undefined);
        return { plantConfig: this.getState().plantConfig, harvest: this.getState().harvest };
      }
      case 'set_scene_mode': {
        const mode: SceneMode = p.mode === 'focus' ? 'focus' : 'orchard';
        this.setSceneMode(mode);
        return { ok: true, sceneMode: this.sceneMode };
      }
      case 'set_physics_debug': {
        const enabled = Boolean(p.enabled ?? p.debug ?? true);
        this.setPhysicsDebug(enabled);
        return { ok: true, physicsDebug: this.physicsDebug };
      }
      case 'run_focus_scenario': {
        const id = String(p.scenario ?? p.id ?? 'gentle_pick') as FocusScenarioId;
        if (p.wait === true) {
          await this.runFocusScenario(id);
          return {
            ok: true,
            scenario: id,
            completed: true,
            harvest: this.getState().harvest,
          };
        }
        void this.runFocusScenario(id);
        return { ok: true, scenario: id, started: true };
      }
      case 'reset_session': {
        if (this.traceReplayer.isActive()) {
          this.exitReplayMode();
        }
        if (typeof p.platform === 'string') {
          // Unguarded: resetSim() below re-poses the base and arm at their clean start pose
          this.applyPlatformMode(p.platform === 'rover' ? 'rover' : 'quadruped', false);
        }
        if (typeof p.weather === 'string' && p.weather in WEATHER_PRESETS) {
          this.setWeatherPreset(p.weather as WeatherPreset);
        }
        if (typeof p.seed === 'number') {
          this.plantConfig = { ...this.plantConfig, seed: p.seed };
        }
        this.resetSim();
        // Run 2 quick ticks so physics, plants, and optical buffers settle cleanly
        this.stepSimulation(1 / 60);
        this.stepSimulation(1 / 60);
        this.markAllOpticalCamerasDirty();
        return {
          ok: true,
          weather: this.getState().weather,
          platform: this.getState().base.mode,
          seed: this.getState().plantConfig.seed,
          proprioception: this.getProprioception(),
        };
      }
      case 'start_recording': {
        const res = this.startRecording();
        return { ok: true, ...res };
      }
      case 'stop_recording': {
        const res = this.stopRecording();
        return { ok: true, ...res };
      }
      case 'run_demo': {
        const count = typeof p.count === 'number' ? p.count : undefined;
        void this.runAutonomousDemo(count);
        return { started: true };
      }
      case 'pick_berry': {
        const berryId = typeof p.berryId === 'string' ? p.berryId : '';
        if (!berryId) return { ok: false, error: 'Missing berryId' };
        void this.pickBerryById(berryId);
        return { started: true, berryId };
      }
      case 'stop_demo': {
        this.stopHarness();
        return { stopped: true };
      }
      case 'reset_sim': {
        this.resetSim();
        return { reset: true };
      }
      case 'set_viewport_camera': {
        if (typeof p.preset === 'string') {
          this.setViewportCamera(p.preset as ViewportCameraPreset);
        } else if (Array.isArray(p.position) && Array.isArray(p.target)) {
          this.setViewportCamera({
            position: p.position as Vec3Tuple,
            target: p.target as Vec3Tuple,
          });
        }
        return { ok: true };
      }
      case 'finish_task': {
        return { finished: true, summary: String(p.summary ?? 'Task completed'), harvest: this.getState().harvest };
      }
      default:
        return { error: `Unknown command type: ${String((cmd as { type?: unknown }).type)}` };
    }
  }

  // ============================================================================
  // External HTTP/SSE Bridge Relay (connects to server/bridgePlugin.ts)
  // ============================================================================

  private connectHttpBridge(): void {
    if (typeof window === 'undefined' || typeof EventSource === 'undefined') return;
    // Only connect in dev server (bridge middleware is mounted on Vite dev server)
    if (!import.meta.env.DEV || this.disposed) return;

    if (this.sseReconnectTimer) {
      clearTimeout(this.sseReconnectTimer);
      this.sseReconnectTimer = null;
    }
    if (this.sseSource) {
      try {
        this.sseSource.close();
      } catch {
        // ignore
      }
      this.sseSource = null;
    }

    const scheduleReconnect = () => {
      if (this.disposed || this.sseReconnectTimer) return;
      this.sseReconnectTimer = setTimeout(() => {
        this.sseReconnectTimer = null;
        if (!this.disposed) {
          this.connectHttpBridge();
        }
      }, 1500);
    };

    try {
      // A headless pilot page (sim-runner adds `bridge=pilot`) registers as such, so the bridge never routes the
      // pilot's commands to a viewer tab opened on the same port
      const role =
        new URLSearchParams(window.location.search).get('bridge') === 'pilot' ? '?role=pilot' : '';
      const es = new EventSource(`/api/sim/internal/events${role}`);
      this.sseSource = es;
      es.onopen = () => {
        this.pushStateToBridge();
      };
      es.onmessage = async (ev) => {
        try {
          const msg = JSON.parse(ev.data) as {
            id?: string;
            command?:
              | SimCommand
              | { type: '__get_state' | '__get_proprioception' | '__drain_keyframes' };
          };
          if (!msg.id || !msg.command) return;
          let result: unknown;
          let ok = true;
          let error: string | undefined;
          try {
            if (msg.command.type === '__get_state') {
              result = this.getState();
            } else if (msg.command.type === '__get_proprioception') {
              result = this.getProprioception();
            } else if (msg.command.type === '__drain_keyframes') {
              result = {
                keyframes: this.drainKeyframes(),
                recording: this.traceRecorder.isRecording(),
              };
            } else {
              result = await this.executeCommand(msg.command as SimCommand);
            }
          } catch (err) {
            ok = false;
            error = err instanceof Error ? err.message : String(err);
          }
          await fetch('/api/sim/internal/command-result', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: msg.id, ok, result, error }),
          });
        } catch {
          // Ignore malformed bridge frames
        }
      };
      es.onerror = () => {
        // Automatically reconnect cleanly if Vite dev server restarts
        if (es.readyState === EventSource.CLOSED) {
          if (this.sseSource === es) {
            this.sseSource = null;
          }
          scheduleReconnect();
        }
      };
    } catch {
      scheduleReconnect();
    }
  }

  private pushStateToBridge(): void {
    if (!import.meta.env.DEV || !this.sseSource || this.sseSource.readyState !== EventSource.OPEN) {
      return;
    }
    const snap = this.getState();
    fetch('/api/sim/internal/state', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(snap),
    }).catch(() => {
      // Non-fatal
    });
  }

  public dispose(): void {
    this.disposed = true;
    this.flushSimWaiters();
    this.stopFocusScenario();
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this.baseVelRemainingSimSec = null;
    if (this.sseReconnectTimer) {
      clearTimeout(this.sseReconnectTimer);
      this.sseReconnectTimer = null;
    }
    if (this.sseSource) {
      this.sseSource.close();
      this.sseSource = null;
    }
    this.resizeObserver?.disconnect();
    window.removeEventListener('resize', this.handleResize);
    this.controls.dispose();
    this.postFx.dispose();
    this.focusLab.dispose();

    this.cameras?.dispose();
    this.plants?.dispose();
    this.robot?.dispose();
    this.platform?.dispose();
    this.environment?.dispose();
    this.physics.dispose();

    this.renderer.dispose();
    if (this.renderer.domElement.parentElement === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
    if (window.__SIM__ === this) {
      delete window.__SIM__;
    }
  }
}
