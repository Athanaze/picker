import * as THREE from 'three';
import {
  WEATHER_PRESETS,
  type WeatherConfig,
  type WeatherPreset,
} from '../types/sim';
import type { WindField } from './WindField';

const SKY_VERTEX_SHADER = /* glsl */ `
  varying vec3 vWorldDir;

  void main() {
    vWorldDir = normalize(position);
    // Strip camera translation so the procedural sky sits cleanly at infinity for every camera
    vec3 viewDirPos = mat3(viewMatrix) * position;
    vec4 clipPos = projectionMatrix * vec4(viewDirPos, 1.0);
    gl_Position = vec4(clipPos.xy, clipPos.w * 0.9999, clipPos.w);
  }
`;

const SKY_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uSunDir;
  uniform float uSunElev;
  uniform float uCloudCover;
  uniform float uRainIntensity;
  uniform float uTime;
  uniform vec2 uCloudOffset;
  uniform vec3 uZenithColor;
  uniform vec3 uHorizonColor;
  uniform vec3 uSunGlowColor;
  uniform vec3 uGroundColor;
  uniform float uNightFactor;

  varying vec3 vWorldDir;

  float hash21(vec2 p) {
    p = fract(p * vec2(123.34, 456.21));
    p += dot(p, p + 45.32);
    return fract(p.x * p.y);
  }

  float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
  }

  float fbmClouds(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    mat2 rot = mat2(0.80, -0.60, 0.60, 0.80);
    for (int i = 0; i < 5; i++) {
      v += a * vnoise(p);
      p = rot * p * 2.04 + vec2(17.1, 31.7);
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec3 dir = normalize(vWorldDir);
    float y = dir.y;
    float sunDot = max(dot(dir, uSunDir), 0.0);

    // 1. Rayleigh vertical atmospheric gradient
    float horizonPow = pow(1.0 - clamp(max(y, 0.0), 0.0, 1.0), 3.1);
    vec3 skyCol = mix(uZenithColor, uHorizonColor, horizonPow);

    // Warm anti-solar/solar twilight band near horizon
    float horizonBand = exp(-abs(y) * 9.5);
    float dLen = length(dir.xz);
    float sLen = length(uSunDir.xz);
    vec2 dirH = dLen > 1e-4 ? dir.xz / dLen : vec2(1.0, 0.0);
    vec2 sunH = sLen > 1e-4 ? uSunDir.xz / sLen : vec2(1.0, 0.0);
    float sunAzAlign = pow(max(dot(dirH, sunH), 0.0), 2.5);
    float goldenMask = clamp(1.0 - smoothstep(0.18, 0.68, uSunElev), 0.0, 1.0) * (1.0 - uCloudCover * 0.65);
    skyCol += uSunGlowColor * horizonBand * (0.28 + 0.52 * sunAzAlign) * goldenMask;

    // 2. Mie forward scattering aureole + solar disc
    float clearFactor = 1.0 - clamp(uCloudCover * 0.82 + uRainIntensity * 0.35, 0.0, 0.96);
    float mieBroad = pow(sunDot, 5.5) * 0.34 * clearFactor;
    float mieTight = pow(sunDot, 56.0) * 0.72 * clearFactor;
    float sunDisc = smoothstep(0.99915, 0.99972, sunDot) * 3.8 * clearFactor * (1.0 - uNightFactor * 0.85);
    skyCol += uSunGlowColor * (mieBroad + mieTight) + vec3(1.0, 0.96, 0.88) * sunDisc;

    // 3. Procedural volumetric-feel drifting cumulus + wispy cirrus cloud deck on curved dome
    if (y > 0.008) {
      vec2 domeUv = dir.xz / (y + 0.16) * 0.56 + uCloudOffset;
      // Domain warp for natural billowing sunlit cumulus shapes
      vec2 warp = vec2(
        fbmClouds(domeUv * 0.9 + vec2(3.1, 7.4)),
        fbmClouds(domeUv * 0.9 + vec2(11.8, 2.6))
      ) - 0.5;
      vec2 cloudUv = domeUv + warp * 0.36;

      float baseField = fbmClouds(cloudUv * 1.15);
      float detailField = fbmClouds(cloudUv * 2.85 - uCloudOffset * 0.55);
      float combined = baseField * 0.70 + detailField * 0.30;

      // Calibrated threshold so Golden Hour (0.22) & Midday (0.12) show crisp sunlit fair-weather cumulus!
      float effCover = clamp(uCloudCover, 0.0, 1.0);
      float threshold = mix(0.61, 0.20, pow(effCover, 0.72));
      float softness = mix(0.16, 0.28, effCover);
      float cumulusAlpha = smoothstep(threshold, threshold + softness, combined);
      cumulusAlpha *= mix(0.76, 1.0, effCover) * smoothstep(0.01, 0.08, effCover);

      // High-altitude wispy sunlit cirrus streaks visible even on nearly clear mornings
      vec2 cirrusUv = dir.xz / (y + 0.24) * vec2(0.32, 1.15) + uCloudOffset * 0.65;
      float cirrusField = fbmClouds(cirrusUv * 1.6 + warp * 0.45);
      float cirrusAlpha = smoothstep(0.56, 0.80, cirrusField) * 0.28 * (1.0 - effCover * 0.55) * (1.0 - uNightFactor * 0.7);

      float cloudAlpha = clamp(cumulusAlpha + cirrusAlpha * (1.0 - cumulusAlpha), 0.0, 1.0);

      // Directional self-shadowing sample offset toward sun for glowing cumulus tops & golden/silver linings
      vec2 sunStep = uSunDir.xz * 0.11;
      float sunSample = fbmClouds((cloudUv + sunStep) * 1.15) * 0.70 + detailField * 0.30;
      float litEdge = clamp(1.0 - smoothstep(threshold - 0.05, threshold + 0.28, sunSample) * 0.85, 0.14, 1.0);
      float forwardScatter = pow(sunDot, 4.0) * (1.0 - uRainIntensity * 0.65) * 0.58;

      // Cloud albedo: luminous sunlit warm-white cumulus tops, soft cool blue-grey shaded undersides
      vec3 cloudLight = mix(vec3(1.02, 1.02, 1.04), uSunGlowColor * 1.18, goldenMask * 0.68);
      cloudLight *= mix(1.0, 0.54, uRainIntensity) * mix(1.0, 0.26, uNightFactor);

      vec3 cloudShadow = mix(uZenithColor * 0.68 + vec3(0.18, 0.21, 0.26), vec3(0.24, 0.28, 0.33), uRainIntensity);
      cloudShadow *= mix(1.0, 0.34, uNightFactor);

      vec3 cloudCol = mix(cloudShadow, cloudLight, clamp(litEdge * 0.88 + forwardScatter, 0.0, 1.0));
      cloudCol += uSunGlowColor * pow(sunDot, 10.0) * (1.0 - cloudAlpha * 0.52) * 0.44 * (1.0 - uRainIntensity * 0.7);

      // Keep clouds crisp right down near the treeline horizon before melting into warm atmospheric haze
      float horizonFade = smoothstep(0.010, 0.095, y);
      skyCol = mix(skyCol, cloudCol, cloudAlpha * horizonFade);
    }

    // 4. Crisp pinpoint stars during twilight dusk (circular points, zero blocky texels!)
    if (uNightFactor > 0.15 && y > 0.10) {
      vec2 starGrid = dir.xz / (y + 0.22) * 95.0;
      vec2 starCell = floor(starGrid);
      vec2 starFrac = fract(starGrid);
      float starRand = hash21(starCell);
      if (starRand > 0.978) {
        vec2 starCenter = vec2(hash21(starCell + 13.7), hash21(starCell + 41.3)) * 0.6 + 0.2;
        float dist = length(starFrac - starCenter);
        float pinpoint = smoothstep(0.16, 0.03, dist);
        float twinkle = 0.65 + 0.35 * sin(uTime * 2.4 + starRand * 628.0);
        float starMask = smoothstep(0.10, 0.38, y) * (1.0 - uCloudCover * 0.82) * uNightFactor;
        skyCol += vec3(0.88, 0.93, 1.0) * pinpoint * twinkle * starMask * 0.85;
      }
    }

    // 5. Below-horizon earth bounce for clean PMREM reflections
    if (y < 0.0) {
      float groundMix = smoothstep(0.0, -0.22, y);
      skyCol = mix(uHorizonColor * 0.85, uGroundColor, groundMix);
    }

    gl_FragColor = vec4(skyCol, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }
`;

export interface SkyWeatherCallbacks {
  onWetnessChange?: (wetness: number) => void;
}

/**
 * Dynamic Physical Sky Dome (Rayleigh + Mie + Drifting Clouds), PMREM IBL generator,
 * Primary Sunlight + Soft Shadows + Fill/Bounce Lights, Fog, and 3D Wind-Slanted Rain.
 */
export class SkyWeatherSystem {
  public readonly group = new THREE.Group();
  public readonly sunLight: THREE.DirectionalLight;

  private readonly hemiLight: THREE.HemisphereLight;
  private readonly bounceLight: THREE.DirectionalLight;
  private readonly skyMesh: THREE.Mesh;
  private readonly skyMaterial: THREE.ShaderMaterial;

  // Dedicated offscreen environment scene for fast PMREM IBL generation
  private readonly envScene: THREE.Scene;
  private readonly envSkyMesh: THREE.Mesh;
  private pmremGenerator: THREE.PMREMGenerator | null = null;
  private currentEnvRT: THREE.WebGLRenderTarget | null = null;
  private pmremDirty = true;
  private pmremForceImmediate = true;
  private lastPmremUpdateSec = -10;

  // 3D rain streaks
  private readonly rainCount = 1500;
  private readonly rainBounds = { halfX: 5.5, maxY: 5.2, halfZ: 5.5, centerX: 0.3, centerZ: -0.2 };
  private readonly rainPositions: Float32Array;
  private readonly rainSpeeds: Float32Array;
  private readonly rainLengths: Float32Array;
  private readonly rainGeometry: THREE.BufferGeometry;
  private readonly rainMaterial: THREE.LineBasicMaterial;
  private readonly rainLines: THREE.LineSegments;

  // Current weather & derived lighting state
  private weather: WeatherConfig;
  private wetness = 0;
  private ambientLightScale = 1.0;
  private readonly sunDir = new THREE.Vector3();
  private readonly fogColor = new THREE.Color();
  private readonly tmpWind = new THREE.Vector3();
  private readonly shadowCenter = new THREE.Vector3(0.25, 0.45, -0.2);
  private cloudOffset = new THREE.Vector2(0, 0);
  private readonly callbacks: SkyWeatherCallbacks;

  constructor(initialConfig?: Partial<WeatherConfig>, callbacks: SkyWeatherCallbacks = {}) {
    this.group.name = 'SkyWeatherSystem';
    this.callbacks = callbacks;

    const basePreset: WeatherPreset = initialConfig?.preset ?? 'golden_hour';
    this.weather = {
      ...WEATHER_PRESETS[basePreset],
      ...initialConfig,
    };

    // 1. Procedural Sky Dome shader material
    this.skyMaterial = new THREE.ShaderMaterial({
      vertexShader: SKY_VERTEX_SHADER,
      fragmentShader: SKY_FRAGMENT_SHADER,
      side: THREE.BackSide,
      depthTest: true,
      depthFunc: THREE.LessEqualDepth,
      depthWrite: false,
      fog: false,
      toneMapped: true,
      uniforms: {
        uSunDir: { value: new THREE.Vector3(0, 1, 0) },
        uSunElev: { value: 0.3 },
        uCloudCover: { value: this.weather.cloudCover },
        uRainIntensity: { value: this.weather.rainIntensity },
        uTime: { value: 0 },
        uCloudOffset: { value: new THREE.Vector2(0, 0) },
        uZenithColor: { value: new THREE.Color('#275bb5') },
        uHorizonColor: { value: new THREE.Color('#c8d9eb') },
        uSunGlowColor: { value: new THREE.Color('#ffbe78') },
        uGroundColor: { value: new THREE.Color('#3d3828') },
        uNightFactor: { value: 0 },
      },
    });

    const skyGeo = new THREE.SphereGeometry(50, 40, 24);
    this.skyMesh = new THREE.Mesh(skyGeo, this.skyMaterial);
    this.skyMesh.name = 'ProceduralSkyDome';
    this.skyMesh.frustumCulled = false;
    this.skyMesh.renderOrder = -100;
    this.group.add(this.skyMesh);

    // Offscreen sky scene for fast PMREM IBL
    this.envScene = new THREE.Scene();
    const envGeo = new THREE.SphereGeometry(20, 32, 16);
    this.envSkyMesh = new THREE.Mesh(envGeo, this.skyMaterial);
    this.envScene.add(this.envSkyMesh);

    // 2. Primary directional sunlight with high-res tight shadow frustum
    this.sunLight = new THREE.DirectionalLight(0xfff0d4, 2.8);
    this.sunLight.name = 'PrimarySunLight';
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    this.sunLight.shadow.camera.near = 0.5;
    this.sunLight.shadow.camera.far = 26;
    const d = 3.4;
    this.sunLight.shadow.camera.left = -d;
    this.sunLight.shadow.camera.right = d;
    this.sunLight.shadow.camera.top = 2.8;
    this.sunLight.shadow.camera.bottom = -2.8;
    this.sunLight.shadow.bias = -0.00035;
    this.sunLight.shadow.normalBias = 0.016;
    this.sunLight.shadow.radius = 2.2;
    this.sunLight.target.position.copy(this.shadowCenter);
    this.group.add(this.sunLight);
    this.group.add(this.sunLight.target);

    // 3. Sky hemisphere fill + subtle warm earth-bounce directional fill
    this.hemiLight = new THREE.HemisphereLight(0x9ec0e8, 0x5c4a32, 0.7);
    this.hemiLight.name = 'SkyHemisphereLight';
    this.group.add(this.hemiLight);

    this.bounceLight = new THREE.DirectionalLight(0xd9b382, 0.32);
    this.bounceLight.name = 'GroundBounceLight';
    this.bounceLight.castShadow = false;
    this.bounceLight.position.set(3, 1.5, -2);
    this.group.add(this.bounceLight);

    // 4. 3D Raindrop streak particle system
    this.rainPositions = new Float32Array(this.rainCount * 6);
    this.rainSpeeds = new Float32Array(this.rainCount);
    this.rainLengths = new Float32Array(this.rainCount);
    this.initRainDrops();

    this.rainGeometry = new THREE.BufferGeometry();
    this.rainGeometry.setAttribute(
      'position',
      new THREE.BufferAttribute(this.rainPositions, 3),
    );
    this.rainMaterial = new THREE.LineBasicMaterial({
      color: 0xcbdcf0,
      transparent: true,
      opacity: 0,
      depthWrite: false,
      blending: THREE.NormalBlending,
    });
    this.rainLines = new THREE.LineSegments(this.rainGeometry, this.rainMaterial);
    this.rainLines.name = 'RainStreakParticles';
    this.rainLines.frustumCulled = false;
    this.rainLines.visible = false;
    this.group.add(this.rainLines);

    // Apply initial weather lighting
    this.applyWeatherLighting(true);
  }

  private initRainDrops(): void {
    // Deterministic PRNG for clean repeatable rain distribution
    let s = 31415926;
    const rng = () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = Math.imul(s ^ (s >>> 15), 1 | s);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };

    const { halfX, maxY, halfZ, centerX, centerZ } = this.rainBounds;
    for (let i = 0; i < this.rainCount; i++) {
      const x = centerX + (rng() * 2 - 1) * halfX;
      const y = rng() * maxY;
      const z = centerZ + (rng() * 2 - 1) * halfZ;
      const len = 0.14 + rng() * 0.15;
      this.rainSpeeds[i] = 6.8 + rng() * 3.0;
      this.rainLengths[i] = len;

      const idx = i * 6;
      this.rainPositions[idx] = x;
      this.rainPositions[idx + 1] = y;
      this.rainPositions[idx + 2] = z;
      this.rainPositions[idx + 3] = x;
      this.rainPositions[idx + 4] = y + len;
      this.rainPositions[idx + 5] = z;
    }
  }

  public getWeather(): WeatherConfig {
    return { ...this.weather };
  }

  public getWetness(): number {
    return this.wetness;
  }

  /** Normalized outdoor daylight intensity scalar [0.08 dusk .. 1.0 bright sun] */
  public getAmbientLightScale(): number {
    return this.ambientLightScale;
  }

  public setFocusPoint(x: number, y: number, z: number): void {
    this.shadowCenter.set(x, y, z);
    this.sunLight.target.position.copy(this.shadowCenter);
    this.updateSunPosition();
  }

  public setWeather(config: Partial<WeatherConfig>): void {
    const prev = this.weather;
    const presetChanged = config.preset !== undefined && config.preset !== prev.preset;
    const base =
      config.preset !== undefined && WEATHER_PRESETS[config.preset]
        ? { ...WEATHER_PRESETS[config.preset] }
        : { ...prev };

    // When switching presets cleanly, preset defaults apply first and any explicit overrides win
    this.weather = {
      ...base,
      ...config,
    };

    const lightingChanged =
      presetChanged ||
      Math.abs(this.weather.sunElevationDeg - prev.sunElevationDeg) > 0.25 ||
      Math.abs(this.weather.sunAzimuthDeg - prev.sunAzimuthDeg) > 0.5 ||
      Math.abs(this.weather.cloudCover - prev.cloudCover) > 0.02 ||
      Math.abs(this.weather.rainIntensity - prev.rainIntensity) > 0.02;

    this.applyWeatherLighting(lightingChanged, presetChanged);
  }

  private updateSunPosition(): void {
    const elevRad = THREE.MathUtils.degToRad(this.weather.sunElevationDeg);
    const azRad = THREE.MathUtils.degToRad(this.weather.sunAzimuthDeg);

    // Compass azimuth: 0 = -Z (forward), 90 = +X (hero row), 180 = +Z, 270 = -X (across aisle)
    const cosEl = Math.cos(elevRad);
    this.sunDir.set(
      Math.sin(azRad) * cosEl,
      Math.sin(elevRad),
      -Math.cos(azRad) * cosEl,
    ).normalize();

    // Keep shadow-casting directional light slightly above horizon even at twilight dusk
    const lightElev = Math.max(0.14, this.sunDir.y);
    const lightDir = new THREE.Vector3(this.sunDir.x, lightElev, this.sunDir.z).normalize();
    this.sunLight.position.copy(this.shadowCenter).addScaledVector(lightDir, 13.5);
    this.sunLight.target.position.copy(this.shadowCenter);
    this.sunLight.target.updateMatrixWorld();

    // Opposite warm earth-bounce fill light
    this.bounceLight.position
      .copy(this.shadowCenter)
      .add(new THREE.Vector3(-this.sunDir.x * 5.0, 2.0, -this.sunDir.z * 5.0));
  }

  private applyWeatherLighting(markPmremDirty: boolean, forceImmediatePmrem = false): void {
    const w = this.weather;
    this.updateSunPosition();

    const elevDeg = w.sunElevationDeg;
    const cloud = THREE.MathUtils.clamp(w.cloudCover, 0, 1);
    const rain = THREE.MathUtils.clamp(w.rainIntensity, 0, 1);

    // Smooth atmospheric regimes:
    // nightFactor: 1.0 at dusk (<= 2 deg), fading to 0 by 10 deg
    const nightFactor = 1.0 - THREE.MathUtils.smoothstep(elevDeg, 0.5, 10.5);
    // goldenFactor: peaks around 8..24 deg (golden hour!)
    const goldenRise = THREE.MathUtils.smoothstep(elevDeg, 1.0, 11.0);
    const goldenFall = 1.0 - THREE.MathUtils.smoothstep(elevDeg, 20.0, 42.0);
    const goldenFactor = goldenRise * goldenFall * (1.0 - cloud * 0.72);
    // daylightFactor: 0 at deep dusk, 1 at full daytime
    const daylightFactor = THREE.MathUtils.smoothstep(elevDeg, 0.0, 16.0);

    // Sky palette computation — crisp airy azure daylight with warm horizon haze & luminous blue-hour dusk
    const zenithDay = new THREE.Color('#246fd6');
    const zenithGold = new THREE.Color('#2f78d6');
    const zenithOvercast = new THREE.Color('#8d9dad');
    const zenithRain = new THREE.Color('#52606e');
    const zenithDusk = new THREE.Color('#1f3f7a');

    const zenithCol = zenithDay
      .clone()
      .lerp(zenithGold, goldenFactor * 0.70)
      .lerp(zenithOvercast, cloud * 0.82)
      .lerp(zenithRain, rain * 0.72)
      .lerp(zenithDusk, nightFactor * 0.92);

    const horizonDay = new THREE.Color('#cde5f8');
    const horizonGold = new THREE.Color('#f7dcb8');
    const horizonOvercast = new THREE.Color('#c3ced8');
    const horizonRain = new THREE.Color('#7a8896');
    const horizonDusk = new THREE.Color('#5a6d9e');

    const horizonCol = horizonDay
      .clone()
      .lerp(horizonGold, goldenFactor * 0.85)
      .lerp(horizonOvercast, cloud * 0.85)
      .lerp(horizonRain, rain * 0.68)
      .lerp(horizonDusk, nightFactor * 0.88);

    const sunGlowDay = new THREE.Color('#fff9ec');
    const sunGlowGold = new THREE.Color('#ffcf86');
    const sunGlowDusk = new THREE.Color('#eb824a');
    const sunGlowCol = sunGlowDay
      .clone()
      .lerp(sunGlowGold, goldenFactor)
      .lerp(sunGlowDusk, nightFactor * 0.88)
      .lerp(new THREE.Color('#c8d2dc'), cloud * 0.62);

    // Sunlit orchard foliage & warm earth bounce below horizon for clean PMREM reflections
    const groundCol = new THREE.Color('#5e7840')
      .lerp(new THREE.Color('#3c4738'), rain * 0.55)
      .lerp(new THREE.Color('#233252'), nightFactor * 0.85);

    // Update sky shader uniforms
    const u = this.skyMaterial.uniforms;
    u.uSunDir.value.copy(this.sunDir);
    u.uSunElev.value = Math.max(0, this.sunDir.y);
    u.uCloudCover.value = cloud;
    u.uRainIntensity.value = rain;
    u.uZenithColor.value.copy(zenithCol);
    u.uHorizonColor.value.copy(horizonCol);
    u.uSunGlowColor.value.copy(sunGlowCol);
    u.uGroundColor.value.copy(groundCol);
    u.uNightFactor.value = nightFactor;

    // Primary sunlight color & intensity: crisp sun-drenched outdoor daylight & readable twilight rim
    const sunCol = new THREE.Color('#fffaf0')
      .lerp(new THREE.Color('#ffebd0'), goldenFactor * 0.78)
      .lerp(new THREE.Color('#dce6f2'), cloud * 0.58)
      .lerp(new THREE.Color('#8cb2ee'), nightFactor * 0.90);
    this.sunLight.color.copy(sunCol);

    const clearSunIntensity = THREE.MathUtils.lerp(3.75, 4.45, THREE.MathUtils.smoothstep(elevDeg, 16, 65));
    const cloudAtten = THREE.MathUtils.lerp(1.0, 0.30, Math.pow(cloud, 1.35));
    const rainAtten = THREE.MathUtils.lerp(1.0, 0.64, rain);
    const duskBase = 0.62;
    this.sunLight.intensity = THREE.MathUtils.lerp(
      duskBase,
      clearSunIntensity * cloudAtten * rainAtten,
      daylightFactor,
    );

    // Soften shadows naturally when overcast
    this.sunLight.shadow.radius = THREE.MathUtils.lerp(2.2, 5.0, cloud);

    // Lush airy sky-blue + sunlit leaf-green hemisphere fill (eliminates crushed black shadows!)
    const hemiSky = zenithCol.clone().lerp(horizonCol, 0.60);
    const hemiGround = new THREE.Color('#648244')
      .lerp(new THREE.Color('#44523d'), rain * 0.52)
      .lerp(new THREE.Color('#2c3d62'), nightFactor * 0.85);
    this.hemiLight.color.copy(hemiSky);
    this.hemiLight.groundColor.copy(hemiGround);
    this.hemiLight.intensity =
      THREE.MathUtils.lerp(0.78, THREE.MathUtils.lerp(1.22, 1.54, cloud), daylightFactor) *
      THREE.MathUtils.lerp(1.0, 0.80, rain);

    // Opposing sunlit foliage/sky bounce fill so shaded canopy & robot undersides stay vibrant & readable
    this.bounceLight.color
      .set('#d9e8bd')
      .lerp(new THREE.Color('#b6c8dc'), cloud * 0.62)
      .lerp(new THREE.Color('#6c94d8'), nightFactor * 0.90);
    this.bounceLight.intensity =
      THREE.MathUtils.lerp(0.26, 0.56 * (1 - cloud * 0.42), daylightFactor) *
      (1 - rain * 0.35);

    // Compute normalized outdoor light scalar [0.08 dusk .. 1.0 bright daylight]
    this.ambientLightScale = THREE.MathUtils.clamp(
      THREE.MathUtils.lerp(0.08, 1.0, daylightFactor) *
        THREE.MathUtils.lerp(1.0, 0.68, cloud * 0.65) *
        THREE.MathUtils.lerp(1.0, 0.72, rain),
      0.06,
      1.0,
    );

    // Atmospheric distance fog color matching horizon
    this.fogColor.copy(horizonCol).lerp(zenithCol, 0.14);

    // Rain visuals & surface wetness callback
    this.rainLines.visible = rain > 0.01;
    this.rainMaterial.opacity = THREE.MathUtils.clamp(rain * 0.52, 0, 0.62);
    this.rainMaterial.color
      .set('#d4e3f4')
      .lerp(new THREE.Color('#8699b0'), rain * 0.35)
      .lerp(new THREE.Color('#5a6f92'), nightFactor * 0.75);

    const newWetness = THREE.MathUtils.clamp(rain * 1.15, 0, 1);
    if (Math.abs(newWetness - this.wetness) > 0.001) {
      this.wetness = newWetness;
      this.callbacks.onWetnessChange?.(this.wetness);
    }

    if (markPmremDirty) {
      this.pmremDirty = true;
      if (forceImmediatePmrem) {
        this.pmremForceImmediate = true;
      }
    }
  }

  public update(
    dt: number,
    elapsedSec: number,
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    windField: WindField,
  ): void {
    const safeDt = Math.min(Math.max(dt, 0), 0.1);

    // 1. Drift clouds smoothly with wind
    windField.getMeanWindVector(this.tmpWind);
    const driftScale = 0.0045;
    this.cloudOffset.x += (this.tmpWind.x * 0.35 + 0.18) * driftScale * safeDt;
    this.cloudOffset.y += (this.tmpWind.z * 0.35 + 0.08) * driftScale * safeDt;
    this.skyMaterial.uniforms.uCloudOffset.value.copy(this.cloudOffset);
    this.skyMaterial.uniforms.uTime.value = elapsedSec;

    // 2. Sync scene atmospheric fog & fallback background color
    const effectiveFogDensity = Math.max(
      0.0015,
      this.weather.fogDensity + this.weather.rainIntensity * 0.009,
    );
    if (scene.fog instanceof THREE.FogExp2) {
      scene.fog.color.copy(this.fogColor);
      scene.fog.density = effectiveFogDensity;
    } else {
      scene.fog = new THREE.FogExp2(this.fogColor.getHex(), effectiveFogDensity);
    }
    if (scene.background instanceof THREE.Color) {
      scene.background.copy(this.fogColor);
    } else {
      scene.background = this.fogColor.clone();
    }

    // 3. Regenerate dynamic PMREM IBL map when weather/sun changes (immediate on preset switch, throttled on slider drags)
    if (
      this.pmremDirty &&
      (this.pmremForceImmediate || elapsedSec - this.lastPmremUpdateSec > 0.14)
    ) {
      this.rebuildPmrem(renderer, scene);
      this.pmremDirty = false;
      this.pmremForceImmediate = false;
      this.lastPmremUpdateSec = elapsedSec;
    }

    // Keep IBL intensity bright & airy in daylight, luminous blue-hour in dusk
    const elevDeg = this.weather.sunElevationDeg;
    const daylight = THREE.MathUtils.smoothstep(elevDeg, 0.0, 14.0);
    const rain = this.weather.rainIntensity;
    scene.environmentIntensity =
      THREE.MathUtils.lerp(0.56, 1.22, daylight) * THREE.MathUtils.lerp(1.0, 0.78, rain);

    // 4. Animate wind-slanted 3D raindrop streaks
    if (this.rainLines.visible && safeDt > 0) {
      this.updateRainParticles(safeDt, this.tmpWind);
    }
  }

  private rebuildPmrem(renderer: THREE.WebGLRenderer, scene: THREE.Scene): void {
    if (!this.pmremGenerator) {
      this.pmremGenerator = new THREE.PMREMGenerator(renderer);
      this.pmremGenerator.compileEquirectangularShader();
    }
    const prevRT = this.currentEnvRT;
    // Slight blur sigma = 0.025 produces smooth realistic diffuse & glossy berry/metal reflections
    const nextRT = this.pmremGenerator.fromScene(this.envScene, 0.025);
    scene.environment = nextRT.texture;
    this.currentEnvRT = nextRT;
    if (prevRT) {
      prevRT.dispose();
    }
  }

  private updateRainParticles(dt: number, meanWind: THREE.Vector3): void {
    const pos = this.rainPositions;
    const { halfX, maxY, halfZ, centerX, centerZ } = this.rainBounds;
    const minX = centerX - halfX;
    const maxX = centerX + halfX;
    const minZ = centerZ - halfZ;
    const maxZ = centerZ + halfZ;
    const spanX = halfX * 2;
    const spanZ = halfZ * 2;

    const windVx = meanWind.x * 0.42;
    const windVz = meanWind.z * 0.42;
    const streakSlantX = windVx * 0.028;
    const streakSlantZ = windVz * 0.028;

    for (let i = 0; i < this.rainCount; i++) {
      const idx = i * 6;
      const speed = this.rainSpeeds[i];
      const len = this.rainLengths[i];

      let x = pos[idx] + windVx * dt;
      let y = pos[idx + 1] - speed * dt;
      let z = pos[idx + 2] + windVz * dt;

      if (y < 0.02) {
        y += maxY;
      }
      if (x < minX) x += spanX;
      else if (x > maxX) x -= spanX;
      if (z < minZ) z += spanZ;
      else if (z > maxZ) z -= spanZ;

      pos[idx] = x;
      pos[idx + 1] = y;
      pos[idx + 2] = z;
      pos[idx + 3] = x - streakSlantX;
      pos[idx + 4] = y + len;
      pos[idx + 5] = z - streakSlantZ;
    }

    const attr = this.rainGeometry.getAttribute('position') as THREE.BufferAttribute;
    attr.needsUpdate = true;
  }

  public dispose(): void {
    this.skyMesh.geometry.dispose();
    this.envSkyMesh.geometry.dispose();
    this.skyMaterial.dispose();
    this.rainGeometry.dispose();
    this.rainMaterial.dispose();
    if (this.currentEnvRT) {
      this.currentEnvRT.dispose();
      this.currentEnvRT = null;
    }
    if (this.pmremGenerator) {
      this.pmremGenerator.dispose();
      this.pmremGenerator = null;
    }
  }
}
