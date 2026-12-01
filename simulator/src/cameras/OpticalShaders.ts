import * as THREE from 'three';

/**
 * Fullscreen quad vertex shader for optical post-processing, bokeh pre-gather,
 * depth export, and autofocus measurement.
 * Supports uFlipY so GPU readback via readRenderTargetPixels outputs directly in top-down
 * Canvas 2D row order without any CPU row-flipping pass.
 */
export const OPTICAL_VERTEX_SHADER = /* glsl */ `
  uniform float uFlipY;
  varying vec2 vUv;

  void main() {
    vUv = vec2(uv.x, mix(uv.y, 1.0 - uv.y, uFlipY));
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

/**
 * 2x1 GPU depth probe shader (single tiny pass, zero alpha packing hazards):
 * - Pixel 0 (x < 1.0): Center-weighted 5-point autofocus depth (0..12m) packed in R/G (16-bit).
 * - Pixel 1 (x >= 1.0): Narrow-cone center-spot ToF rangefinder depth (0..2.0m) packed in R/G (16-bit),
 *   with B = 1.0 when a real surface is within [0.03m, 1.50m] or B = 0.0 for sky/out-of-range.
 */
export const AUTOFOCUS_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D tDepth;
  uniform float uCameraNear;
  uniform float uCameraFar;
  uniform float uMaxRange;

  varying vec2 vUv;

  float linearizeDepth(float depthSample) {
    float z = depthSample * 2.0 - 1.0;
    return (2.0 * uCameraNear * uCameraFar) /
           max(0.0001, (uCameraFar + uCameraNear - z * (uCameraFar - uCameraNear)));
  }

  void main() {
    vec2 c = vec2(0.5, 0.5);

    if (gl_FragCoord.x < 1.0) {
      // Pixel 0: Center-weighted 5-point autofocus zone
      float d0 = linearizeDepth(texture2D(tDepth, c).r);
      float d1 = linearizeDepth(texture2D(tDepth, c + vec2( 0.035,  0.000)).r);
      float d2 = linearizeDepth(texture2D(tDepth, c + vec2(-0.035,  0.000)).r);
      float d3 = linearizeDepth(texture2D(tDepth, c + vec2( 0.000,  0.035)).r);
      float d4 = linearizeDepth(texture2D(tDepth, c + vec2( 0.000, -0.035)).r);

      float avg = (d0 * 0.40 + (d1 + d2 + d3 + d4) * 0.15);
      float nearSubject = min(d0, min(min(d1, d2), min(d3, d4)));
      float focusDepth = mix(avg, nearSubject, 0.55);
      float norm = clamp(focusDepth / uMaxRange, 0.0, 1.0);

      float scaled = norm * 65535.0;
      float hi = floor(scaled / 256.0) / 255.0;
      float lo = mod(scaled, 256.0) / 255.0;
      gl_FragColor = vec4(hi, lo, 0.0, 1.0);
    } else {
      // Pixel 1: Narrow center-spot VL53L1X ToF laser rangefinder (~2 deg FoV cone)
      float rawCenter = texture2D(tDepth, c).r;
      float r0 = linearizeDepth(rawCenter);
      float r1 = linearizeDepth(texture2D(tDepth, c + vec2( 0.007,  0.000)).r);
      float r2 = linearizeDepth(texture2D(tDepth, c + vec2(-0.007,  0.000)).r);
      float r3 = linearizeDepth(texture2D(tDepth, c + vec2( 0.000,  0.007)).r);
      float r4 = linearizeDepth(texture2D(tDepth, c + vec2( 0.000, -0.007)).r);

      // Center-dominant laser spot reading (rejects sky depth >= 0.9995)
      float spotM = r0 * 0.52 + (r1 + r2 + r3 + r4) * 0.12;
      float valid = (rawCenter < 0.9995 && spotM >= 0.03 && spotM <= 1.50) ? 1.0 : 0.0;
      float norm = clamp(spotM / 2.0, 0.0, 1.0);

      float scaled = norm * 65535.0;
      float hi = floor(scaled / 256.0) / 255.0;
      float lo = mod(scaled, 256.0) / 255.0;
      gl_FragColor = vec4(hi, lo, valid, 1.0);
    }
  }
`;

/**
 * Shared thin-lens Circle of Confusion + distortion GLSL helpers.
 */
const COC_GLSL_HELPERS = /* glsl */ `
  const float PI = 3.14159265359;
  const float GOLDEN_ANGLE = 2.39996323;

  float linearizeDepth(float depthSample) {
    float z = depthSample * 2.0 - 1.0;
    return (2.0 * uCameraNear * uCameraFar) /
           max(0.0001, (uCameraFar + uCameraNear - z * (uCameraFar - uCameraNear)));
  }

  float computeSignedCoCPixels(float depthM) {
    float f = uFocalLengthMm * 0.001;
    float s1 = max(uFocusDistanceM, f + 0.02);
    float s2 = max(depthM, 0.02);
    float N = max(uFStop, 1.0);

    // Physical thin-lens CoC on 36mm full-frame equivalent sensor width
    float rawCocM = (f * f * (s2 - s1)) / (N * s2 * (s1 - f));
    // Smooth aperture hyperfocal calibration: f/16 deep DoF stays sub-pixel sharp while
    // f/1.4-f/2.0 delivers photographic shallow-depth creamy bokeh
    float apertureCurve = pow(2.8 / N, 0.85);
    float cocPx = (rawCocM / 0.036) * uBokehScale * apertureCurve * uResolution.x;

    // 0.85px sensor pixel-pitch deadband keeps in-focus & f/16 regions 100% tack-sharp
    float mag = max(0.0, abs(cocPx) - 0.85);
    return sign(cocPx) * clamp(mag, 0.0, 17.5);
  }

  float interleavedGradientNoise(vec2 pixelPos) {
    vec3 magic = vec3(0.06711056, 0.00583715, 52.9829189);
    return fract(magic.z * fract(dot(pixelPos, magic.xy)));
  }
`;

/**
 * ControlNet / Cosmos-Transfer synchronized linearized Depth Map export shader.
 * Applies identical Brown-Conrady lens distortion so depth pixels align 1:1 with RGB,
 * encoding inverse-log metric depth (near = bright white, far = dark black) ready for
 * StreamDiffusionV2, ComfyUI Depth-ControlNet, and NVIDIA Cosmos-Transfer pipelines.
 */
export const DEPTH_EXPORT_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D tDepth;
  uniform vec2 uResolution;
  uniform float uCameraNear;
  uniform float uCameraFar;
  uniform float uDistortionK1;
  uniform float uDepthVisMaxM;

  varying vec2 vUv;

  float linearizeDepth(float depthSample) {
    float z = depthSample * 2.0 - 1.0;
    return (2.0 * uCameraNear * uCameraFar) /
           max(0.0001, (uCameraFar + uCameraNear - z * (uCameraFar - uCameraNear)));
  }

  vec2 applyLensDistortion(vec2 uv, float k1) {
    vec2 centered = uv * 2.0 - 1.0;
    float aspect = uResolution.x / max(uResolution.y, 1.0);
    vec2 metric = vec2(centered.x * aspect, centered.y);
    float r2Norm = dot(metric, metric) / (aspect * aspect + 1.0);

    float kEff = -k1 * 1.45;
    float k2 = kEff * 0.25;
    float factor = 1.0 + kEff * r2Norm + k2 * r2Norm * r2Norm;
    float cornerFactor = 1.0 + kEff + k2;
    float zoomComp = 1.0 / max(1.0, cornerFactor);
    return (centered * factor * zoomComp) * 0.5 + 0.5;
  }

  void main() {
    vec2 uv = applyLensDistortion(vUv, uDistortionK1);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
      gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0);
      return;
    }
    float depthM = linearizeDepth(texture2D(tDepth, uv).r);
    // Standard ControlNet / Depth-Anything convention: near objects = white (1.0), far = black (0.0)
    float logNear = log2(max(uCameraNear, 0.02) + 0.08);
    float logFar = log2(uDepthVisMaxM + 0.08);
    float norm = clamp((log2(depthM + 0.08) - logNear) / max(0.001, logFar - logNear), 0.0, 1.0);
    float invDepth = 1.0 - norm;
    gl_FragColor = vec4(invDepth, invDepth, invDepth, 1.0);
  }
`;

/**
 * Pass 1: Half-resolution depth-aware bokeh pre-filter.
 * Pre-convolves out-of-focus regions with a 12-tap soft disk while blocking background leak
 * onto sharp foreground silhouettes, completely eliminating Vogel polka-dot stippling.
 */
export const BOKEH_PREBLUR_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D tColor;
  uniform sampler2D tDepth;
  uniform vec2 uResolution;
  uniform float uCameraNear;
  uniform float uCameraFar;
  uniform float uFocalLengthMm;
  uniform float uFStop;
  uniform float uFocusDistanceM;
  uniform float uBokehScale;

  varying vec2 vUv;

  ${COC_GLSL_HELPERS}

  const int PREBLUR_TAPS = 12;

  void main() {
    vec2 texelSize = 1.0 / max(uResolution, vec2(1.0));
    float centerDepth = linearizeDepth(texture2D(tDepth, vUv).r);
    float centerCoc = abs(computeSignedCoCPixels(centerDepth));
    vec3 centerColor = texture2D(tColor, vUv).rgb;

    float preRadius = clamp(centerCoc * 0.42, 0.0, 5.2);
    if (preRadius < 0.75) {
      gl_FragColor = vec4(centerColor, clamp(centerCoc / 17.5, 0.0, 1.0));
      return;
    }

    float rotAngle = interleavedGradientNoise(gl_FragCoord.xy) * 2.0 * PI;
    float cosR = cos(rotAngle);
    float sinR = sin(rotAngle);
    mat2 rotMat = mat2(cosR, -sinR, sinR, cosR);

    vec3 accum = centerColor * 1.25;
    float totalW = 1.25;

    for (int i = 1; i <= PREBLUR_TAPS; i++) {
      float fi = float(i);
      float frac = sqrt((fi - 0.35) / float(PREBLUR_TAPS));
      float theta = fi * GOLDEN_ANGLE;
      vec2 offset = rotMat * vec2(cos(theta), sin(theta)) * (frac * preRadius);
      vec2 sUv = clamp(vUv + offset * texelSize, 0.002, 0.998);

      float sDepth = linearizeDepth(texture2D(tDepth, sUv).r);
      float sCoc = abs(computeSignedCoCPixels(sDepth));

      float isBg = smoothstep(centerDepth - 0.03, centerDepth + 0.03, sDepth);
      float effCoc = mix(max(centerCoc, sCoc), min(centerCoc, sCoc), isBg);
      float w = smoothstep(0.4, 2.2, effCoc) * (1.0 - frac * 0.25);

      if (w > 0.001) {
        vec3 sCol = texture2D(tColor, sUv).rgb;
        float sLuma = dot(sCol, vec3(0.2126, 0.7152, 0.0722));
        float hiBoost = 1.0 + smoothstep(0.65, 1.8, sLuma) * 0.45;
        accum += sCol * (w * hiBoost);
        totalW += w * hiBoost;
      }
    }

    gl_FragColor = vec4(accum / max(totalW, 0.0001), clamp(centerCoc / 17.5, 0.0, 1.0));
  }
`;

/**
 * Pass 2: Full-resolution mirrorless/machine-vision photographic optics shader:
 * 1. Corner-normalized Brown-Conrady radial lens distortion with exact overscan fill
 * 2. Razor-sharp f/16 fast path + creamy stipple-free 32-tap jittered Vogel disk DoF
 * 3. AMD FidelityFX Contrast-Adaptive Sharpening (CAS) in in-focus regions
 * 4. Radial lateral chromatic aberration & natural cos^4 optical vignetting
 * 5. Calibrated daylight/dusk linear exposure (synced with renderer exposure) + EV + ISO gain
 * 6. Blender-grade AgX Tone Mapping (or ACES Filmic) -> exact sRGB
 * 7. Physically modeled Poisson shot + Gaussian read/chroma sensor noise
 */
export const OPTICAL_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D tColor;
  uniform sampler2D tPreblur;
  uniform sampler2D tDepth;
  uniform vec2 uResolution;
  uniform float uCameraNear;
  uniform float uCameraFar;

  // Physical optics parameters
  uniform float uFocalLengthMm;       // 35mm-equivalent focal length (12..85mm)
  uniform float uFStop;               // Aperture f-number (1.4 .. 16.0)
  uniform float uFocusDistanceM;      // Focus plane distance in meters
  uniform float uBokehScale;          // Optical CoC calibration scalar
  uniform float uDistortionK1;        // Brown-Conrady k1 (-0.35 barrel .. +0.35 pincushion)
  uniform float uChromaticAberration; // Lateral CA intensity (0 .. 1)
  uniform float uVignette;            // Optical cos^4 vignette strength (0 .. 1.5)
  uniform float uExposureEv;          // User exposure compensation in EV (-3 .. +3)
  uniform float uRendererExposure;    // Syncs with main viewport daylight/dusk exposure
  uniform float uIso;                 // Sensor ISO (100 .. 6400)
  uniform float uSensorNoise;         // Noise multiplier (0 .. 2)
  uniform float uCasSharpness;        // Contrast-adaptive sharpening in sharp regions (0..1)
  uniform float uUseAgX;              // 1.0 = AgX photographic tone mapping, 0.0 = ACES
  uniform float uTime;                // Animated seed for real-time sensor grain

  varying vec2 vUv;

  ${COC_GLSL_HELPERS}

  const int BOKEH_SAMPLES = 32;

  vec2 applyLensDistortion(vec2 uv, float k1) {
    vec2 centered = uv * 2.0 - 1.0;
    float aspect = uResolution.x / max(uResolution.y, 1.0);
    vec2 metric = vec2(centered.x * aspect, centered.y);
    float r2Norm = dot(metric, metric) / (aspect * aspect + 1.0);

    float kEff = -k1 * 1.45;
    float k2 = kEff * 0.25;
    float factor = 1.0 + kEff * r2Norm + k2 * r2Norm * r2Norm;

    float cornerFactor = 1.0 + kEff + k2;
    float zoomComp = 1.0 / max(1.0, cornerFactor);
    vec2 srcCentered = centered * factor * zoomComp;
    return srcCentered * 0.5 + 0.5;
  }

  float hash13(vec3 p3) {
    p3 = fract(p3 * 0.1031);
    p3 += dot(p3, p3.zyx + 31.32);
    return fract((p3.x + p3.y) * p3.z);
  }

  float gaussNoise(vec2 px, float seed) {
    float u1 = hash13(vec3(px, seed));
    float u2 = hash13(vec3(px + vec2(17.13, 43.71), seed + 13.7));
    return (u1 + u2 - 1.0);
  }

  vec3 sampleColorCA(vec2 uv, float caAmount, float preblurMix) {
    vec2 clamped = clamp(uv, 0.001, 0.999);
    if (caAmount <= 0.0005) {
      vec3 sharp = texture2D(tColor, clamped).rgb;
      if (preblurMix <= 0.001) return sharp;
      return mix(sharp, texture2D(tPreblur, clamped).rgb, preblurMix);
    }
    vec2 fromCenter = uv - 0.5;
    float rDist = length(fromCenter);
    vec2 shift = fromCenter * (caAmount * 0.018 * (0.35 + rDist * 1.55));
    vec2 uvR = clamp(uv + shift, 0.001, 0.999);
    vec2 uvB = clamp(uv - shift, 0.001, 0.999);

    vec3 sharp = vec3(
      texture2D(tColor, uvR).r,
      texture2D(tColor, clamped).g,
      texture2D(tColor, uvB).b
    );
    if (preblurMix <= 0.001) return sharp;
    vec3 soft = vec3(
      texture2D(tPreblur, uvR).r,
      texture2D(tPreblur, clamped).g,
      texture2D(tPreblur, uvB).b
    );
    return mix(sharp, soft, preblurMix);
  }

  // AMD FidelityFX CAS (5-tap ringing-free contrast-adaptive sharpening in linear space)
  vec3 applyCAS(vec2 uv, vec3 center, vec2 texelSize, float sharpness) {
    if (sharpness <= 0.01) return center;
    vec3 n = texture2D(tColor, clamp(uv + vec2(0.0, -texelSize.y), 0.001, 0.999)).rgb;
    vec3 s = texture2D(tColor, clamp(uv + vec2(0.0,  texelSize.y), 0.001, 0.999)).rgb;
    vec3 e = texture2D(tColor, clamp(uv + vec2( texelSize.x, 0.0), 0.001, 0.999)).rgb;
    vec3 w = texture2D(tColor, clamp(uv + vec2(-texelSize.x, 0.0), 0.001, 0.999)).rgb;

    vec3 minRGB = min(center, min(min(n, s), min(e, w)));
    vec3 maxRGB = max(center, max(max(n, s), max(e, w)));
    vec3 amp = clamp(min(minRGB, vec3(2.0) - maxRGB) / max(maxRGB, vec3(0.001)), 0.0, 1.0);
    amp = sqrt(amp);
    float peak = -1.0 / mix(8.0, 5.0, clamp(sharpness, 0.0, 1.0));
    vec3 weight = amp * peak;

    vec3 sharpened = (center + (n + s + e + w) * weight) / max(vec3(0.001), vec3(1.0) + 4.0 * weight);
    return max(vec3(0.0), sharpened);
  }

  // Blender-grade AgX Tone Mapping (preserves vibrant crimson berries & backlit chartreuse leaves)
  vec3 agxDefaultContrastApprox(vec3 x) {
    vec3 x2 = x * x;
    vec3 x4 = x2 * x2;
    return + 15.5     * x4 * x2
           - 40.14    * x4 * x
           + 31.96    * x4
           - 6.868    * x2 * x
           + 0.4298   * x2
           + 0.1191   * x
           - 0.00232;
  }

  vec3 agxToneMap(vec3 col) {
    const mat3 agxMat = mat3(
      0.842479062253094, 0.0423282422610123, 0.0423756549057051,
      0.0784335999999992, 0.878468636469772, 0.0784336,
      0.0792237451477643, 0.0791661274605434, 0.879142973793104
    );
    const mat3 agxMatInv = mat3(
      1.19687900512017, -0.0528968517574562, -0.0529716355144438,
      -0.0980208811401368, 1.15190312990417, -0.0980434501171241,
      -0.0990297440797205, -0.0989611768448433, 1.15107367264116
    );
    const float minEv = -12.47393;
    const float maxEv = 4.026069;

    vec3 val = agxMat * max(col, vec3(1e-6));
    val = clamp(log2(val), vec3(minEv), vec3(maxEv));
    val = (val - vec3(minEv)) / (maxEv - minEv);
    val = agxDefaultContrastApprox(val);
    val = agxMatInv * val;

    // Crisp DSLR "AgX Punchy" contrast, deep black toe anchor & vivid berry saturation
    // harmonized with main viewport PostFXPipeline LookDev
    val = clamp((val - vec3(0.016)) / 0.984, 0.0, 1.0);
    float luma = dot(val, vec3(0.2126, 0.7152, 0.0722));
    val = mix(vec3(luma), val, 1.20);
    // Warm sunlit crimson/gold micro-balance while keeping emerald foliage shadows rich
    vec3 warmMid = val * vec3(1.015, 1.002, 0.985);
    val = mix(val, warmMid, smoothstep(0.08, 0.75, luma));
    val = pow(clamp(val, 0.0, 1.0), vec3(1.14));
    return clamp(val, 0.0, 1.0);
  }

  vec3 acesFilm(vec3 x) {
    const float a = 2.51;
    const float b = 0.03;
    const float c = 2.43;
    const float d = 0.59;
    const float e = 0.14;
    return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
  }

  vec3 linearToSRGB(vec3 lin) {
    vec3 low = lin * 12.92;
    vec3 high = 1.055 * pow(max(lin, vec3(0.0)), vec3(1.0 / 2.4)) - 0.055;
    return mix(low, high, step(vec3(0.0031308), lin));
  }

  void main() {
    // 1. Radial lens distortion
    vec2 uv = applyLensDistortion(vUv, uDistortionK1);

    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
      gl_FragColor = vec4(0.012, 0.014, 0.018, 1.0);
      return;
    }

    vec2 texelSize = 1.0 / max(uResolution, vec2(1.0));
    float centerDepth = linearizeDepth(texture2D(tDepth, uv).r);
    float centerCoc = abs(computeSignedCoCPixels(centerDepth));

    float fgProbeRadius = (uFStop >= 5.6) ? 0.0 : clamp(9.0 / pow(uFStop, 1.45), 0.0, 6.2);
    float maxSearchRadius = max(centerCoc, fgProbeRadius);

    float centerPreMix = smoothstep(2.4, 6.4, centerCoc);
    vec3 centerColor = sampleColorCA(uv, uChromaticAberration, centerPreMix);
    vec3 color = centerColor;

    // 2. Creamy stipple-free 32-tap jittered Vogel disk bokeh gather
    if (maxSearchRadius > 0.55) {
      float ignA = interleavedGradientNoise(gl_FragCoord.xy);
      float ignR = interleavedGradientNoise(gl_FragCoord.xy + vec2(37.0, 19.0));
      float rotAngle = ignA * 2.0 * PI;
      float cosR = cos(rotAngle);
      float sinR = sin(rotAngle);
      mat2 rotMat = mat2(cosR, -sinR, sinR, cosR);

      float centerLuma = dot(centerColor, vec3(0.2126, 0.7152, 0.0722));
      float centerBoost = 1.0 + smoothstep(0.65, 1.8, centerLuma) * clamp(centerCoc * 0.07, 0.0, 0.8);
      vec3 accumColor = centerColor * centerBoost;
      float totalWeight = centerBoost;

      for (int i = 1; i <= BOKEH_SAMPLES; i++) {
        float fi = float(i);
        float jitter = (fract(ignR + fi * 0.61803399) - 0.5) * 0.55;
        float frac = sqrt(clamp((fi - 0.5 + jitter) / float(BOKEH_SAMPLES), 0.01, 1.0));
        float theta = fi * GOLDEN_ANGLE;
        vec2 disk = rotMat * vec2(cos(theta), sin(theta)) * frac;

        float sampleRadiusPx = frac * maxSearchRadius;
        vec2 sampleUv = clamp(uv + disk * maxSearchRadius * texelSize, 0.002, 0.998);

        float sampleDepth = linearizeDepth(texture2D(tDepth, sampleUv).r);
        float sampleCoc = abs(computeSignedCoCPixels(sampleDepth));

        float isBackground = smoothstep(centerDepth - 0.028, centerDepth + 0.028, sampleDepth);
        float effectiveCoc = mix(max(centerCoc, sampleCoc), min(centerCoc, sampleCoc), isBackground);

        float feather = max(1.35, effectiveCoc * 0.22);
        float w = smoothstep(sampleRadiusPx - feather, sampleRadiusPx + feather * 0.65, effectiveCoc + 0.35);

        if (w > 0.001) {
          float preMix = smoothstep(2.0, 5.8, effectiveCoc);
          vec3 sCol = sampleColorCA(sampleUv, uChromaticAberration, preMix);
          float sLuma = dot(sCol, vec3(0.2126, 0.7152, 0.0722));
          float bokehHighlight = 1.0 + smoothstep(0.60, 1.9, sLuma) * clamp(effectiveCoc * 0.11, 0.0, 1.35);
          float radialSoft = 1.0 - 0.22 * frac * frac;
          float finalW = w * bokehHighlight * radialSoft;
          accumColor += sCol * finalW;
          totalWeight += finalW;
        }
      }

      color = accumColor / max(totalWeight, 0.0001);
    }

    // 3. Contrast-Adaptive Sharpening (CAS) exclusively in sharp in-focus pixels
    float sharpMask = 1.0 - smoothstep(0.2, 1.4, centerCoc);
    if (sharpMask > 0.05 && uCasSharpness > 0.01) {
      color = mix(color, applyCAS(uv, color, texelSize, uCasSharpness), sharpMask);
    }

    // 4. Natural cos^4 optical vignetting
    vec2 vigPos = (vUv - 0.5) * 2.0;
    float r2 = dot(vigPos, vigPos);
    float fStopVigBonus = clamp((2.8 - uFStop) * 0.07, 0.0, 0.16);
    float vigStrength = max(0.0, uVignette + fStopVigBonus);
    float vig = 1.0 / pow(1.0 + vigStrength * r2 * 0.55, 2.0);
    color *= vig;

    // 5. Calibrated photographic exposure (synced to scene daylight/dusk + user EV + ISO gain)
    float isoStops = log2(max(uIso, 100.0) / 100.0);
    float exposureMult = uRendererExposure * pow(2.0, uExposureEv) * pow(2.0, isoStops * 0.22);
    color *= exposureMult;

    // 6. Blender-grade AgX (or ACES Filmic) tone mapping -> sRGB
    vec3 srgb;
    if (uUseAgX > 0.5) {
      // agxToneMap already outputs display-encoded punchy sRGB response
      srgb = agxToneMap(color);
    } else {
      srgb = linearToSRGB(acesFilm(color));
    }

    // 7. Physically modeled sensor noise + subtle organic photographic micro-grain
    if (uSensorNoise > 0.001) {
      float isoNoiseScale = (0.0065 + pow(max(uIso, 100.0) / 100.0, 0.74) * 0.020) * uSensorNoise;
      float tSeed = floor(uTime * 24.0) * 0.37;
      vec2 px = gl_FragCoord.xy;

      float nLuma = gaussNoise(px, tSeed);
      float nR = gaussNoise(px + vec2(3.1, 7.3), tSeed + 5.1);
      float nG = gaussNoise(px + vec2(11.7, 2.9), tSeed + 11.3);
      float nB = gaussNoise(px + vec2(5.3, 19.1), tSeed + 19.7);

      float luma = dot(srgb, vec3(0.2126, 0.7152, 0.0722));
      float shotAmp = sqrt(max(luma, 0.02)) * isoNoiseScale * 0.82;
      float readAmp = (1.0 - smoothstep(0.0, 0.45, luma)) * isoNoiseScale * 1.15;

      vec3 chromaNoise = vec3(nR, nG * 0.7, nB * 1.15) * (readAmp * 0.68 + shotAmp * 0.22);
      vec3 lumaNoise = vec3(nLuma) * (shotAmp + readAmp * 0.80);

      srgb = clamp(srgb + lumaNoise + chromaNoise, 0.0, 1.0);
    }

    gl_FragColor = vec4(srgb, 1.0);
  }
`;

export function createBokehPreblurMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: OPTICAL_VERTEX_SHADER,
    fragmentShader: BOKEH_PREBLUR_FRAGMENT_SHADER,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uFlipY: { value: 0.0 },
      tColor: { value: null },
      tDepth: { value: null },
      uResolution: { value: new THREE.Vector2(512, 384) },
      uCameraNear: { value: 0.02 },
      uCameraFar: { value: 60.0 },
      uFocalLengthMm: { value: 28.0 },
      uFStop: { value: 2.0 },
      uFocusDistanceM: { value: 0.18 },
      uBokehScale: { value: 0.90 },
    },
  });
}

export function createOpticalMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: OPTICAL_VERTEX_SHADER,
    fragmentShader: OPTICAL_FRAGMENT_SHADER,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uFlipY: { value: 1.0 },
      tColor: { value: null },
      tPreblur: { value: null },
      tDepth: { value: null },
      uResolution: { value: new THREE.Vector2(512, 384) },
      uCameraNear: { value: 0.02 },
      uCameraFar: { value: 60.0 },
      uFocalLengthMm: { value: 28.0 },
      uFStop: { value: 2.0 },
      uFocusDistanceM: { value: 0.18 },
      uBokehScale: { value: 0.90 },
      uDistortionK1: { value: -0.12 },
      uChromaticAberration: { value: 0.18 },
      uVignette: { value: 0.28 },
      uExposureEv: { value: 0.0 },
      uRendererExposure: { value: 1.22 },
      uIso: { value: 400 },
      uSensorNoise: { value: 0.25 },
      uCasSharpness: { value: 0.36 },
      uUseAgX: { value: 1.0 },
      uTime: { value: 0.0 },
    },
  });
}

export function createAutofocusMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: OPTICAL_VERTEX_SHADER,
    fragmentShader: AUTOFOCUS_FRAGMENT_SHADER,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uFlipY: { value: 0.0 },
      tDepth: { value: null },
      uCameraNear: { value: 0.02 },
      uCameraFar: { value: 60.0 },
      uMaxRange: { value: 12.0 },
    },
  });
}

export function createDepthExportMaterial(): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    vertexShader: OPTICAL_VERTEX_SHADER,
    fragmentShader: DEPTH_EXPORT_FRAGMENT_SHADER,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uFlipY: { value: 1.0 },
      tDepth: { value: null },
      uResolution: { value: new THREE.Vector2(512, 384) },
      uCameraNear: { value: 0.02 },
      uCameraFar: { value: 60.0 },
      uDistortionK1: { value: -0.12 },
      uDepthVisMaxM: { value: 6.0 },
    },
  });
}
