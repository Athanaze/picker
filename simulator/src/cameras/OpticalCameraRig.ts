import * as THREE from 'three';
import {
  DEFAULT_OPTICAL_PARAMS,
  OPTICAL_CAMERA_IDS,
  OPTICAL_PARAM_LIMITS,
  opticalFocalMmFromFov,
  opticalFovFromFocalMm,
  type CameraCaptureResult,
  type IOpticalCameraRig,
  type OpticalCameraId,
  type OpticalParams,
  type WorldPose,
} from '../types/sim';
import {
  createAutofocusMaterial,
  createBokehPreblurMaterial,
  createDepthExportMaterial,
  createOpticalMaterial,
} from './OpticalShaders';


/**
 * Demand-driven live refresh (CPU): every camera render is a full scene pass plus two synchronous
 * GPU readbacks (~10 ms of main-thread time), so renderAll() only refreshes cameras a UI canvas is
 * actually showing. CameraDeck blits each visible tile / the open inspector at ~22 Hz; a blit within
 * this window marks the camera as live-consumed. Observe / GET /api/sim/cameras / trace captures and
 * the wrist rangefinder never depend on this: they render fresh on demand.
 */
const LIVE_DEMAND_WINDOW_MS = 600;
/** Live refresh period of a camera shown only as a 148x104 CameraDeck thumbnail (5 Hz). */
const TILE_REFRESH_MS = 200;
/** Live refresh period of the camera shown in the enlarged 300x225 inspector (~15 Hz). */
const INSPECTOR_REFRESH_MS = 66;
/** Blit targets at least this large are the inspector, not a thumbnail tile. */
const INSPECTOR_MIN_BLIT_PX = 40000;
/** Headless browsers have no human viewer (screenshots only): keep visible tiles ~1 s fresh. */
const HEADLESS_REFRESH_MS = 1000;
/** Continuous-AF time constant (1/s) of the autofocus smoothing. */
const AF_TRACK_RATE = 8.0;

const IS_HEADLESS_BROWSER =
  typeof navigator !== 'undefined' &&
  (/HeadlessChrome/.test(navigator.userAgent) || navigator.webdriver === true);

interface CameraSlot {
  id: OpticalCameraId;
  params: OpticalParams;
  camera: THREE.PerspectiveCamera;
  sceneTarget: THREE.WebGLRenderTarget;
  preblurTarget: THREE.WebGLRenderTarget;
  outputTarget: THREE.WebGLRenderTarget;
  pixelBuffer: Uint8Array;
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D;
  imageData: ImageData;
  depthPixelBuffer: Uint8Array;
  depthCanvas: HTMLCanvasElement;
  depthCtx: CanvasRenderingContext2D;
  depthImageData: ImageData;
  effectiveFocusM: number;
  centerRangefinderM: number | null;
  lastRenderTimeSec: number;
  lastTimestampMs: number;
  hasRendered: boolean;
  dirty: boolean;
  /** Date.now() of the last UI blit of this camera (any size) / of an inspector-sized blit */
  lastDemandMs: number;
  lastInspectorDemandMs: number;
}

/**
 * Multi-camera physical optics simulation rig for the raspberry-harvesting robot.
 *
 * Features:
 *  - Per-camera WebGLRenderTarget + real THREE.DepthTexture ('wrist', 'mast', 'front')
 *  - GPU 5-point center-weighted autofocus depth probe
 *  - Two-pass stipple-free photographic Bokeh DoF (half-res pre-gather + 32-tap jittered Vogel disk)
 *  - Razor-sharp f/16 deep focus + creamy f/1.4 shallow bokeh
 *  - AMD FidelityFX CAS sharpening on sharp focal-plane detail
 *  - Blender-grade AgX photographic tone mapping synced with daylight/dusk exposure
 *  - Corner-normalized Brown-Conrady distortion, CA, cos^4 vignette, ISO shot/read/chroma grain
 *  - Pixel-aligned linearized Depth PNG export (`captureCameraDepthBase64`) for ControlNet / Cosmos-Transfer
 */
export class OpticalCameraRig implements IOpticalCameraRig {
  private readonly slots: Record<OpticalCameraId, CameraSlot>;
  private readonly postScene: THREE.Scene;
  private readonly postCamera: THREE.OrthographicCamera;
  private readonly preblurMaterial: THREE.ShaderMaterial;
  private readonly opticalMaterial: THREE.ShaderMaterial;
  private readonly autofocusMaterial: THREE.ShaderMaterial;
  private readonly depthExportMaterial: THREE.ShaderMaterial;
  private readonly postQuad: THREE.Mesh;
  private readonly afTarget: THREE.WebGLRenderTarget;
  private readonly afPixels = new Uint8Array(8); // 2x1 RGBA8: px0 = AF depth, px1 = ToF rangefinder

  private lastRenderer: THREE.WebGLRenderer | null = null;
  private lastScene: THREE.Scene | null = null;
  private lastElapsedSec = 0;

  constructor(initialOverrides?: Partial<Record<OpticalCameraId, Partial<OpticalParams>>>) {
    this.postCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.postScene = new THREE.Scene();

    this.preblurMaterial = createBokehPreblurMaterial();
    this.opticalMaterial = createOpticalMaterial();
    this.autofocusMaterial = createAutofocusMaterial();
    this.depthExportMaterial = createDepthExportMaterial();

    const quadGeo = new THREE.PlaneGeometry(2, 2);
    this.postQuad = new THREE.Mesh(quadGeo, this.opticalMaterial);
    this.postQuad.frustumCulled = false;
    this.postScene.add(this.postQuad);

    this.afTarget = new THREE.WebGLRenderTarget(2, 1, {
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      depthBuffer: false,
      stencilBuffer: false,
    });

    const createSlot = (id: OpticalCameraId): CameraSlot => {
      const base = DEFAULT_OPTICAL_PARAMS[id];
      const override = initialOverrides?.[id];
      const params: OpticalParams = {
        ...base,
        ...override,
        resolution: {
          w: override?.resolution?.w ?? base.resolution.w,
          h: override?.resolution?.h ?? base.resolution.h,
        },
      };

      const { w, h } = params.resolution;
      const near = id === 'wrist' ? 0.015 : 0.04;
      const far = id === 'wrist' ? 35.0 : 95.0;
      const camera = new THREE.PerspectiveCamera(params.fovDeg, w / h, near, far);
      camera.matrixAutoUpdate = true;

      const targets = this.allocateTargets(w, h);

      return {
        id,
        params,
        camera,
        ...targets,
        effectiveFocusM: params.focusDistanceM,
        centerRangefinderM: null,
        lastRenderTimeSec: -10,
        lastTimestampMs: 0,
        hasRendered: false,
        dirty: true,
        lastDemandMs: -Infinity,
        lastInspectorDemandMs: -Infinity,
      };
    };

    this.slots = {
      wrist: createSlot('wrist'),
      mast: createSlot('mast'),
      front: createSlot('front'),
    };
  }

  private allocateTargets(w: number, h: number) {
    const depthTexture = new THREE.DepthTexture(w, h);
    depthTexture.format = THREE.DepthFormat;
    depthTexture.type = THREE.UnsignedIntType;
    depthTexture.minFilter = THREE.NearestFilter;
    depthTexture.magFilter = THREE.NearestFilter;

    const sceneTarget = new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      depthBuffer: true,
      stencilBuffer: false,
      depthTexture,
    });

    const preblurTarget = new THREE.WebGLRenderTarget(
      Math.max(64, Math.floor(w / 2)),
      Math.max(48, Math.floor(h / 2)),
      {
        minFilter: THREE.LinearFilter,
        magFilter: THREE.LinearFilter,
        format: THREE.RGBAFormat,
        type: THREE.UnsignedByteType,
        depthBuffer: false,
        stencilBuffer: false,
      },
    );

    const outputTarget = new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      depthBuffer: false,
      stencilBuffer: false,
    });

    const pixelBuffer = new Uint8Array(w * h * 4);
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) {
      throw new Error('OpticalCameraRig: Failed to acquire 2D canvas context');
    }
    const imageData = ctx.createImageData(w, h);
    ctx.fillStyle = '#0b1018';
    ctx.fillRect(0, 0, w, h);

    const depthPixelBuffer = new Uint8Array(w * h * 4);
    const depthCanvas = document.createElement('canvas');
    depthCanvas.width = w;
    depthCanvas.height = h;
    const depthCtx = depthCanvas.getContext('2d');
    if (!depthCtx) {
      throw new Error('OpticalCameraRig: Failed to acquire depth 2D canvas context');
    }
    const depthImageData = depthCtx.createImageData(w, h);

    return {
      sceneTarget,
      preblurTarget,
      outputTarget,
      pixelBuffer,
      canvas,
      ctx,
      imageData,
      depthPixelBuffer,
      depthCanvas,
      depthCtx,
      depthImageData,
    };
  }

  private resizeSlot(slot: CameraSlot, w: number, h: number): void {
    const clampedW = Math.max(128, Math.min(1280, Math.round(w)));
    const clampedH = Math.max(96, Math.min(960, Math.round(h)));
    if (slot.canvas.width === clampedW && slot.canvas.height === clampedH) return;

    slot.sceneTarget.depthTexture?.dispose();
    slot.sceneTarget.dispose();
    slot.preblurTarget.dispose();
    slot.outputTarget.dispose();

    const allocated = this.allocateTargets(clampedW, clampedH);
    slot.sceneTarget = allocated.sceneTarget;
    slot.preblurTarget = allocated.preblurTarget;
    slot.outputTarget = allocated.outputTarget;
    slot.pixelBuffer = allocated.pixelBuffer;
    slot.canvas = allocated.canvas;
    slot.ctx = allocated.ctx;
    slot.imageData = allocated.imageData;
    slot.depthPixelBuffer = allocated.depthPixelBuffer;
    slot.depthCanvas = allocated.depthCanvas;
    slot.depthCtx = allocated.depthCtx;
    slot.depthImageData = allocated.depthImageData;
    slot.camera.aspect = clampedW / clampedH;
    slot.camera.updateProjectionMatrix();
    slot.dirty = true;
  }

  public markAllDirty(): void {
    for (const id of OPTICAL_CAMERA_IDS) {
      this.slots[id].dirty = true;
    }
  }

  public markDirty(id: OpticalCameraId): void {
    this.slots[id].dirty = true;
  }

  public setCameraPose(id: OpticalCameraId, pose: WorldPose): void {
    const slot = this.slots[id];
    slot.camera.position.copy(pose.position);
    slot.camera.quaternion.copy(pose.quaternion);
    slot.camera.updateMatrixWorld(true);
  }

  public setParams(id: OpticalCameraId, next: Partial<OpticalParams>): void {
    const slot = this.slots[id];
    const prev = slot.params;

    const merged: OpticalParams = {
      ...prev,
      ...next,
      id,
      resolution: next.resolution
        ? { w: next.resolution.w, h: next.resolution.h }
        : { ...prev.resolution },
    };

    const L = OPTICAL_PARAM_LIMITS;
    if (next.focalLengthMm !== undefined && next.fovDeg === undefined) {
      const f = Math.max(L.focalLengthMm.min, Math.min(L.focalLengthMm.max, next.focalLengthMm));
      merged.focalLengthMm = f;
      merged.fovDeg = opticalFovFromFocalMm(f);
    } else if (next.fovDeg !== undefined && next.focalLengthMm === undefined) {
      const fov = Math.max(L.fovDeg.min, Math.min(L.fovDeg.max, next.fovDeg));
      merged.fovDeg = fov;
      merged.focalLengthMm = opticalFocalMmFromFov(fov);
    }

    merged.fStop = Math.max(L.fStop.min, Math.min(L.fStop.max, merged.fStop));
    merged.focusDistanceM = Math.max(L.focusDistanceM.min, Math.min(L.focusDistanceM.max, merged.focusDistanceM));
    merged.exposureEv = Math.max(L.exposureEv.min, Math.min(L.exposureEv.max, merged.exposureEv));
    merged.iso = Math.max(100, Math.min(6400, merged.iso));
    merged.distortionK1 = Math.max(-0.35, Math.min(0.35, merged.distortionK1));
    merged.chromaticAberration = Math.max(0, Math.min(1.0, merged.chromaticAberration));
    merged.vignette = Math.max(0, Math.min(1.5, merged.vignette));
    merged.sensorNoise = Math.max(0, Math.min(2.0, merged.sensorNoise));

    slot.params = merged;
    if (!merged.autofocus) {
      slot.effectiveFocusM = merged.focusDistanceM;
    }

    if (
      merged.resolution.w !== prev.resolution.w ||
      merged.resolution.h !== prev.resolution.h
    ) {
      this.resizeSlot(slot, merged.resolution.w, merged.resolution.h);
    }

    if (Math.abs(slot.camera.fov - merged.fovDeg) > 0.01) {
      slot.camera.fov = merged.fovDeg;
      slot.camera.updateProjectionMatrix();
    }

    slot.dirty = true;
  }

  public getParams(id: OpticalCameraId): OpticalParams {
    const p = this.slots[id].params;
    return {
      ...p,
      focusDistanceM: p.autofocus
        ? Number(this.slots[id].effectiveFocusM.toFixed(3))
        : p.focusDistanceM,
      resolution: { ...p.resolution },
    };
  }

  public getAllParams(): Record<OpticalCameraId, OpticalParams> {
    return {
      wrist: this.getParams('wrist'),
      mast: this.getParams('mast'),
      front: this.getParams('front'),
    };
  }

  /**
   * Executes the 2x1 GPU depth probe on the slot's existing DepthTexture:
   * - Pixel 0: center-weighted 5-point AF depth (0..12 m)
   * - Pixel 1: narrow center-spot VL53L1X ToF laser rangefinder (0.03..1.50 m, or null if sky/OOR)
   */
  private runGpuDepthProbe(
    slot: CameraSlot,
    renderer: THREE.WebGLRenderer,
  ): { rawAfM: number; rangefinderM: number | null } {
    const afUniforms = this.autofocusMaterial.uniforms;
    afUniforms.tDepth.value = slot.sceneTarget.depthTexture;
    afUniforms.uCameraNear.value = slot.camera.near;
    afUniforms.uCameraFar.value = slot.camera.far;
    afUniforms.uMaxRange.value = 12.0;

    this.postQuad.material = this.autofocusMaterial;
    renderer.setRenderTarget(this.afTarget);
    renderer.render(this.postScene, this.postCamera);
    renderer.readRenderTargetPixels(this.afTarget, 0, 0, 2, 1, this.afPixels);

    const packedAf = this.afPixels[0] * 256 + this.afPixels[1];
    const rawAfM = (packedAf / 65535) * 12.0;

    let rangefinderM: number | null = null;
    if (this.afPixels[6] >= 128) {
      const packedTof = this.afPixels[4] * 256 + this.afPixels[5];
      const tofM = (packedTof / 65535) * 2.0;
      if (tofM >= 0.03 && tofM <= 1.5) {
        rangefinderM = Math.round(tofM * 1000) / 1000;
      }
    }
    return { rawAfM, rangefinderM };
  }

  public renderCamera(
    id: OpticalCameraId,
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    elapsedSec: number,
  ): void {
    this.lastRenderer = renderer;
    this.lastScene = scene;
    this.lastElapsedSec = elapsedSec;

    const slot = this.slots[id];
    const { w, h } = slot.params.resolution;
    const bokehScale = id === 'wrist' ? 0.92 : id === 'mast' ? 0.95 : 0.85;

    const prevTarget = renderer.getRenderTarget();
    const prevXrEnabled = renderer.xr.enabled;
    const prevShadowAutoUpdate = renderer.shadowMap.autoUpdate;
    const prevToneMapping = renderer.toneMapping;
    const prevOutputColorSpace = renderer.outputColorSpace;
    const mainExposure = Math.max(0.55, Math.min(2.2, renderer.toneMappingExposure || 1.22));

    try {
      renderer.xr.enabled = false;
      renderer.shadowMap.autoUpdate = false;

      // 1. Render raw 3D scene + DepthTexture into linear sceneTarget
      renderer.toneMapping = THREE.NoToneMapping;
      renderer.setRenderTarget(slot.sceneTarget);
      renderer.clear(true, true, false);
      renderer.render(scene, slot.camera);

      // 2. GPU 2x1 depth probe: center-weighted macro AF (pixel 0) + VL53L1X ToF center rangefinder (pixel 1).
      // Always runs for 'wrist' (even under manual focus!) so wristRangefinderM stays live.
      let focusDist = slot.params.focusDistanceM;
      const runDepthProbe =
        (slot.params.autofocus || id === 'wrist') && Boolean(slot.sceneTarget.depthTexture);
      if (runDepthProbe && slot.sceneTarget.depthTexture) {
        const { rawAfM, rangefinderM } = this.runGpuDepthProbe(slot, renderer);
        slot.centerRangefinderM = rangefinderM;

        // Clamp wrist macro autofocus to [0.10m, 0.55m] so it never hunts onto distant sky/trees
        if (slot.params.autofocus) {
          const minAf = id === 'wrist' ? 0.10 : 0.07;
          const maxAf = id === 'wrist' ? 0.55 : 6.0;
          const measuredM = Math.max(minAf, Math.min(maxAf, rawAfM));
          if (!slot.hasRendered) {
            slot.effectiveFocusM = measuredM;
          } else {
            // A real continuous-AF lens keeps tracking between our (now demand-driven) renders, so
            // smooth over the true elapsed gap: an on-demand capture after a pause in live rendering
            // gets the converged focus instead of a single 0.25 s smoothing step.
            const gapSec = Math.max(
              elapsedSec - slot.lastRenderTimeSec,
              (Date.now() - slot.lastTimestampMs) / 1000,
            );
            const dt = Math.max(0.016, gapSec);
            const alpha = 1 - Math.exp(-dt * AF_TRACK_RATE);
            slot.effectiveFocusM += (measuredM - slot.effectiveFocusM) * alpha;
          }
          focusDist = slot.effectiveFocusM;
        } else {
          slot.effectiveFocusM = slot.params.focusDistanceM;
          focusDist = slot.params.focusDistanceM;
        }
      } else {
        slot.effectiveFocusM = slot.params.focusDistanceM;
        focusDist = slot.params.focusDistanceM;
      }

      // 3. Pass 1: Half-res depth-aware bokeh pre-filter
      const needsPreblur = slot.params.fStop < 8.0;
      if (needsPreblur) {
        const pu = this.preblurMaterial.uniforms;
        pu.uFlipY.value = 0.0;
        pu.tColor.value = slot.sceneTarget.texture;
        pu.tDepth.value = slot.sceneTarget.depthTexture;
        pu.uResolution.value.set(w, h);
        pu.uCameraNear.value = slot.camera.near;
        pu.uCameraFar.value = slot.camera.far;
        pu.uFocalLengthMm.value = slot.params.focalLengthMm;
        pu.uFStop.value = slot.params.fStop;
        pu.uFocusDistanceM.value = focusDist;
        pu.uBokehScale.value = bokehScale;

        this.postQuad.material = this.preblurMaterial;
        renderer.setRenderTarget(slot.preblurTarget);
        renderer.render(this.postScene, this.postCamera);
      }

      // 4. Pass 2: Full-resolution optical bokeh + CAS + distortion + CA + vignette + AgX + ISO grain
      const u = this.opticalMaterial.uniforms;
      u.uFlipY.value = 1.0;
      u.tColor.value = slot.sceneTarget.texture;
      u.tPreblur.value = needsPreblur ? slot.preblurTarget.texture : slot.sceneTarget.texture;
      u.tDepth.value = slot.sceneTarget.depthTexture;
      u.uResolution.value.set(w, h);
      u.uCameraNear.value = slot.camera.near;
      u.uCameraFar.value = slot.camera.far;
      u.uFocalLengthMm.value = slot.params.focalLengthMm;
      u.uFStop.value = slot.params.fStop;
      u.uFocusDistanceM.value = focusDist;
      u.uBokehScale.value = bokehScale;
      u.uDistortionK1.value = slot.params.distortionK1;
      u.uChromaticAberration.value = slot.params.chromaticAberration;
      u.uVignette.value = slot.params.vignette;
      u.uExposureEv.value = slot.params.exposureEv;
      u.uRendererExposure.value = mainExposure;
      u.uIso.value = slot.params.iso;
      u.uSensorNoise.value = slot.params.sensorNoise;
      u.uCasSharpness.value = 0.36;
      u.uUseAgX.value = 1.0;
      u.uTime.value = elapsedSec;

      this.postQuad.material = this.opticalMaterial;
      renderer.setRenderTarget(slot.outputTarget);
      renderer.render(this.postScene, this.postCamera);

      // 5. Read top-down RGBA8 bytes into persistent offscreen 2D canvas
      renderer.readRenderTargetPixels(slot.outputTarget, 0, 0, w, h, slot.pixelBuffer);
      slot.imageData.data.set(slot.pixelBuffer);
      slot.ctx.putImageData(slot.imageData, 0, 0);

      slot.lastRenderTimeSec = elapsedSec;
      slot.lastTimestampMs = Date.now();
      slot.hasRendered = true;
      slot.dirty = false;
    } finally {
      renderer.setRenderTarget(prevTarget);
      renderer.xr.enabled = prevXrEnabled;
      renderer.shadowMap.autoUpdate = prevShadowAutoUpdate;
      renderer.toneMapping = prevToneMapping;
      renderer.outputColorSpace = prevOutputColorSpace;
    }
  }

  /**
   * Live refresh for UI previews: renders at most ONE camera per call, the most overdue among the
   * cameras a visible CameraDeck tile / inspector is blitting (see LIVE_DEMAND_WINDOW_MS); cameras
   * nobody displays are not rendered at all until a capture requests them.
   */
  public renderAll(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    elapsedSec: number,
  ): void {
    this.lastRenderer = renderer;
    this.lastScene = scene;
    this.lastElapsedSec = elapsedSec;

    const nowMs = Date.now();
    let bestId: OpticalCameraId | null = null;
    let bestOverdue = 1;
    for (const id of OPTICAL_CAMERA_IDS) {
      const slot = this.slots[id];
      if (nowMs - slot.lastDemandMs > LIVE_DEMAND_WINDOW_MS) continue;
      const periodMs = IS_HEADLESS_BROWSER
        ? HEADLESS_REFRESH_MS
        : nowMs - slot.lastInspectorDemandMs <= LIVE_DEMAND_WINDOW_MS
          ? INSPECTOR_REFRESH_MS
          : TILE_REFRESH_MS;
      const overdue =
        !slot.hasRendered || slot.dirty ? Infinity : (nowMs - slot.lastTimestampMs) / periodMs;
      if (overdue >= bestOverdue) {
        bestOverdue = overdue;
        bestId = id;
      }
    }
    if (bestId !== null) {
      this.renderCamera(bestId, renderer, scene, elapsedSec);
    }
  }

  public captureCameraBase64(
    id: OpticalCameraId,
    format: 'image/jpeg' | 'image/png' = 'image/jpeg',
    quality = 0.88,
  ): CameraCaptureResult {
    const slot = this.slots[id];

    if (
      this.lastRenderer &&
      this.lastScene &&
      (!slot.hasRendered || slot.dirty || Date.now() - slot.lastTimestampMs > 90)
    ) {
      this.renderCamera(id, this.lastRenderer, this.lastScene, this.lastElapsedSec);
    }

    const dataUrl =
      format === 'image/png'
        ? slot.canvas.toDataURL('image/png')
        : slot.canvas.toDataURL('image/jpeg', quality);

    return {
      id,
      dataUrl,
      width: slot.canvas.width,
      height: slot.canvas.height,
      timestampMs: slot.lastTimestampMs || Date.now(),
      effectiveFocusM: Number(slot.effectiveFocusM.toFixed(3)),
    };
  }

  /**
   * Renders a pixel-aligned linearized metric depth map PNG (near=white, far=black)
   * matching the camera's radial lens distortion — ready for external AI sim-to-real
   * Depth-ControlNet / StreamDiffusionV2 / NVIDIA Cosmos-Transfer pipelines.
   */
  public captureCameraDepthBase64(
    id: OpticalCameraId,
    minVfovDeg?: number,
  ): {
    id: OpticalCameraId;
    depthDataUrl: string;
    width: number;
    height: number;
    near: number;
    far: number;
    vfovDeg: number;
  } {
    const slot = this.slots[id];
    const { w, h } = slot.params.resolution;
    const ownFov = slot.camera.fov;
    // A co-mounted sensor (the wrist VL53L1X) does not zoom with the lens: render its depth at least minVfovDeg wide
    // (the zoomed image used to clip the ToF ROI, silently narrowing its cone, review); restored right after
    const widen = minVfovDeg !== undefined && Number.isFinite(minVfovDeg) && minVfovDeg > ownFov + 0.01;
    const vfovDeg = widen ? (minVfovDeg as number) : ownFov;

    if (this.lastRenderer && this.lastScene) {
      if (widen) {
        slot.camera.fov = vfovDeg;
        slot.camera.updateProjectionMatrix();
        this.renderCamera(id, this.lastRenderer, this.lastScene, this.lastElapsedSec);
      } else if (!slot.hasRendered || slot.dirty) {
        this.renderCamera(id, this.lastRenderer, this.lastScene, this.lastElapsedSec);
      }

      const renderer = this.lastRenderer;
      const prevTarget = renderer.getRenderTarget();
      const prevXr = renderer.xr.enabled;
      const prevTone = renderer.toneMapping;

      try {
        renderer.xr.enabled = false;
        renderer.toneMapping = THREE.NoToneMapping;

        const du = this.depthExportMaterial.uniforms;
        du.uFlipY.value = 1.0;
        du.tDepth.value = slot.sceneTarget.depthTexture;
        du.uResolution.value.set(w, h);
        du.uCameraNear.value = slot.camera.near;
        du.uCameraFar.value = slot.camera.far;
        du.uDistortionK1.value = slot.params.distortionK1;
        du.uDepthVisMaxM.value = id === 'wrist' ? 2.5 : id === 'mast' ? 5.5 : 10.0;

        this.postQuad.material = this.depthExportMaterial;
        renderer.setRenderTarget(slot.outputTarget);
        renderer.render(this.postScene, this.postCamera);

        renderer.readRenderTargetPixels(
          slot.outputTarget,
          0,
          0,
          w,
          h,
          slot.depthPixelBuffer,
        );
        slot.depthImageData.data.set(slot.depthPixelBuffer);
        slot.depthCtx.putImageData(slot.depthImageData, 0, 0);
      } finally {
        renderer.setRenderTarget(prevTarget);
        renderer.xr.enabled = prevXr;
        renderer.toneMapping = prevTone;
        if (widen) {
          // Back to the lens' own zoom; the next frame re-renders the camera image at it
          slot.camera.fov = ownFov;
          slot.camera.updateProjectionMatrix();
          slot.dirty = true;
        }
      }
    }

    return {
      id,
      depthDataUrl: slot.depthCanvas.toDataURL('image/png'),
      width: w,
      height: h,
      near: slot.camera.near,
      far: slot.camera.far,
      vfovDeg,
    };
  }

  /**
   * Returns the linearized center-spot depth reading in meters (0.03..1.50 m)
   * simulating a cheap VL53L1X center-spot ToF laser rangefinder co-mounted with the lens,
   * or null if aiming at sky / beyond 1.50 m.
   */
  public getCenterRangefinderM(id: OpticalCameraId): number | null {
    const slot = this.slots[id];
    if (
      this.lastRenderer &&
      this.lastScene &&
      (!slot.hasRendered || slot.dirty || Date.now() - slot.lastTimestampMs > 180)
    ) {
      this.renderCamera(id, this.lastRenderer, this.lastScene, this.lastElapsedSec);
    }
    if (
      id !== 'wrist' &&
      !slot.params.autofocus &&
      this.lastRenderer &&
      slot.hasRendered &&
      slot.sceneTarget.depthTexture
    ) {
      const prevTarget = this.lastRenderer.getRenderTarget();
      try {
        const { rangefinderM } = this.runGpuDepthProbe(slot, this.lastRenderer);
        slot.centerRangefinderM = rangefinderM;
      } finally {
        this.lastRenderer.setRenderTarget(prevTarget);
      }
    }
    return slot.centerRangefinderM;
  }

  public blitToCanvas(id: OpticalCameraId, targetCanvas: HTMLCanvasElement): void {
    const slot = this.slots[id];
    const ctx = targetCanvas.getContext('2d');
    if (!ctx) return;

    if (targetCanvas.width <= 0 || targetCanvas.height <= 0) return;

    // A UI canvas showing this camera is the live consumer that keeps renderAll() refreshing it
    const nowMs = Date.now();
    slot.lastDemandMs = nowMs;
    if (targetCanvas.width * targetCanvas.height >= INSPECTOR_MIN_BLIT_PX) {
      slot.lastInspectorDemandMs = nowMs;
    }

    ctx.drawImage(
      slot.canvas,
      0,
      0,
      slot.canvas.width,
      slot.canvas.height,
      0,
      0,
      targetCanvas.width,
      targetCanvas.height,
    );
  }

  public dispose(): void {
    for (const id of OPTICAL_CAMERA_IDS) {
      const slot = this.slots[id];
      slot.sceneTarget.depthTexture?.dispose();
      slot.sceneTarget.dispose();
      slot.preblurTarget.dispose();
      slot.outputTarget.dispose();
    }
    this.afTarget.dispose();
    this.preblurMaterial.dispose();
    this.opticalMaterial.dispose();
    this.autofocusMaterial.dispose();
    this.depthExportMaterial.dispose();
    this.postQuad.geometry.dispose();
  }
}

export function createOpticalCameraRig(
  overrides?: Partial<Record<OpticalCameraId, Partial<OpticalParams>>>,
): OpticalCameraRig {
  return new OpticalCameraRig(overrides);
}
