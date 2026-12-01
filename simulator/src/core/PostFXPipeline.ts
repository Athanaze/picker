import * as THREE from 'three';
import { DEFAULT_POST_FX_CONFIG, type PostFXConfig } from '../types/sim';

const FULLSCREEN_VERTEX_SHADER = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

// Shared depth linearization, 16-bit sqrt-depth packing, IGN, and thin-lens CoC helpers
const SHARED_GLSL_UTILS = /* glsl */ `
const float AO_MAX_DEPTH = 28.0;

float linearizeDepth(float d, float nearZ, float farZ) {
  float zNdc = d * 2.0 - 1.0;
  return (2.0 * nearZ * farZ) / max(farZ + nearZ - zNdc * (farZ - nearZ), 1e-4);
}

// Non-linear sqrt 16-bit depth packing gives sub-millimeter precision in the 0.2m..4m hero zone
// while remaining bit-exact on 8-bit NearestFilter render targets across all WebGL2 implementations.
vec2 packDepth16(float z) {
  float norm = clamp(sqrt(max(z, 0.0) / AO_MAX_DEPTH), 0.0, 1.0);
  float scaled = floor(norm * 65535.0 + 0.5);
  float hi = floor(scaled / 256.0);
  float lo = scaled - hi * 256.0;
  return vec2(hi / 255.0, lo / 255.0);
}

float unpackDepth16(vec2 gb) {
  float hi = floor(gb.x * 255.0 + 0.5);
  float lo = floor(gb.y * 255.0 + 0.5);
  float norm = (hi * 256.0 + lo) / 65535.0;
  return norm * norm * AO_MAX_DEPTH;
}

// Interleaved Gradient Noise (Jimenez 2014) — blue-noise-like high-frequency distribution
float ign(vec2 p) {
  vec3 magic = vec3(0.06711056, 0.00583715, 52.9829189);
  return fract(magic.z * fract(dot(p, magic.xy)));
}

// Physically proportional background thin-lens CoC coupled to camera-to-hero focusDistance.
// Keeps hero arm, robot, and active raspberry bush 100% tack-sharp while smoothly melting
// distant flanking rows & orchard treeline into creamy photographic bokeh.
float computeBgCoc(float z, float focusDist) {
  float focalEnd = focusDist + max(0.16, focusDist * 0.30);
  float relCoc = max(0.0, z - focalEnd) / max(z, 0.12);
  return smoothstep(0.0, 0.66, relCoc);
}
`;

// Pass 1A: Half-Res Multi-Directional Horizon GTAO + Zero-Cost Concave Micro-Crevice AO
const GTAO_FRAGMENT = /* glsl */ `
precision highp float;

uniform sampler2D tDepth;
uniform vec2 uFullTexel;
uniform vec2 uProjScale;
uniform float uNear;
uniform float uFar;

varying vec2 vUv;

${SHARED_GLSL_UTILS}

vec3 getViewPos(vec2 uv, float z) {
  vec2 ndc = uv * 2.0 - 1.0;
  return vec3(ndc * uProjScale * z, -z);
}

void main() {
  float rawDepth = texture2D(tDepth, vUv).r;
  if (rawDepth >= 0.99985) {
    gl_FragColor = vec4(1.0, packDepth16(AO_MAX_DEPTH), 1.0);
    return;
  }

  float zC = linearizeDepth(rawDepth, uNear, uFar);
  if (zC >= 20.0) {
    gl_FragColor = vec4(1.0, packDepth16(zC), 1.0);
    return;
  }

  vec3 P = getViewPos(vUv, zC);

  // Edge-preserving closest-derivative view-space normal reconstruction (avoids silhouette halos)
  vec2 uvL = clamp(vUv - vec2(uFullTexel.x, 0.0), vec2(0.001), vec2(0.999));
  vec2 uvR = clamp(vUv + vec2(uFullTexel.x, 0.0), vec2(0.001), vec2(0.999));
  vec2 uvD = clamp(vUv - vec2(0.0, uFullTexel.y), vec2(0.001), vec2(0.999));
  vec2 uvU = clamp(vUv + vec2(0.0, uFullTexel.y), vec2(0.001), vec2(0.999));

  float zL = linearizeDepth(texture2D(tDepth, uvL).r, uNear, uFar);
  float zR = linearizeDepth(texture2D(tDepth, uvR).r, uNear, uFar);
  float zD = linearizeDepth(texture2D(tDepth, uvD).r, uNear, uFar);
  float zU = linearizeDepth(texture2D(tDepth, uvU).r, uNear, uFar);

  vec3 dPdx = (abs(zR - zC) < abs(zC - zL))
    ? (getViewPos(uvR, zR) - P)
    : (P - getViewPos(uvL, zL));
  vec3 dPdy = (abs(zU - zC) < abs(zC - zD))
    ? (getViewPos(uvU, zU) - P)
    : (P - getViewPos(uvD, zD));

  vec3 crossN = cross(dPdx, dPdy);
  float crossLen = length(crossN);
  vec3 N = (crossLen > 1e-6) ? (crossN / crossLen) : vec3(0.0, 0.0, 1.0);
  if (dot(N, -P) < 0.0) N = -N;

  // Dual-scale world radius: tight crevice pockets at macro close-up, deep foliage/paw contact at hero distance
  float worldRadius = clamp(zC * 0.125, 0.042, 0.24);
  vec2 radUv = vec2(
    worldRadius / max(2.0 * zC * uProjScale.x, 1e-3),
    worldRadius / max(2.0 * zC * uProjScale.y, 1e-3)
  );
  float maxRad = max(radUv.x, radUv.y);
  if (maxRad > 0.058) {
    radUv *= (0.058 / maxRad);
  }

  float baseAngle = ign(gl_FragCoord.xy) * 3.14159265;
  float radJitter = ign(gl_FragCoord.xy + vec2(23.17, 11.43));
  float tNear = 0.20 + 0.24 * radJitter;
  float tFar = 0.56 + 0.42 * radJitter;

  // 3 symmetric slices x 2 opposed sides x 2 steps = 12 half-res horizon depth fetches
  float occSum = 0.0;
  for (int s = 0; s < 3; s++) {
    float theta = baseAngle + float(s) * 1.04719755; // 60 deg slice spacing
    vec2 dir = vec2(cos(theta), sin(theta)) * radUv;

    float maxHPos = 0.0;
    float maxHNeg = 0.0;

    for (int stepIdx = 0; stepIdx < 2; stepIdx++) {
      float t = (stepIdx == 0) ? tNear : tFar;
      vec2 delta = dir * t;

      // Positive horizon ray
      vec2 uvP = clamp(vUv + delta, vec2(0.001), vec2(0.999));
      float rawP = texture2D(tDepth, uvP).r;
      if (rawP < 0.99985) {
        float zS = linearizeDepth(rawP, uNear, uFar);
        vec3 D = getViewPos(uvP, zS) - P;
        float dist = length(D);
        float distNorm = dist / max(worldRadius, 1e-4);
        if (distNorm < 1.0 && dist > 1e-4) {
          float atten = 1.0 - distNorm * distNorm;
          float sinH = dot(D / dist, N);
          maxHPos = max(maxHPos, max(0.0, sinH - 0.065) * atten);
        }
      }

      // Opposed negative horizon ray
      vec2 uvN = clamp(vUv - delta, vec2(0.001), vec2(0.999));
      float rawN = texture2D(tDepth, uvN).r;
      if (rawN < 0.99985) {
        float zS = linearizeDepth(rawN, uNear, uFar);
        vec3 D = getViewPos(uvN, zS) - P;
        float dist = length(D);
        float distNorm = dist / max(worldRadius, 1e-4);
        if (distNorm < 1.0 && dist > 1e-4) {
          float atten = 1.0 - distNorm * distNorm;
          float sinH = dot(D / dist, N);
          maxHNeg = max(maxHNeg, max(0.0, sinH - 0.065) * atten);
        }
      }
    }

    occSum += 0.5 * (
      maxHPos * (0.60 + 0.40 * maxHPos) +
      maxHNeg * (0.60 + 0.40 * maxHNeg)
    );
  }

  // Concave-only micro-crevice darkening from already-fetched 4 neighbors (zero extra taps;
  // identically 0 on tilted flat planes and convex drupelet tops, positive strictly inside valleys)
  float valleyX = max(0.0, min(zC - zL, zC - zR));
  float valleyY = max(0.0, min(zC - zD, zC - zU));
  float microCrevice = clamp((valleyX + valleyY) / max(zC * 0.022, 0.004), 0.0, 0.48);

  float rawOcc = clamp((occSum / 3.0) * 1.52 + microCrevice * 0.36, 0.0, 0.92);
  float distFade = 1.0 - smoothstep(6.0, 19.0, zC);
  float ao = 1.0 - rawOcc * distFade;

  gl_FragColor = vec4(ao, packDepth16(zC), 1.0);
}
`;

// Pass 1B: Half-Res 3x3 Depth-Aware Bilateral Spatial Denoise for GTAO
const GTAO_DENOISE_FRAGMENT = /* glsl */ `
precision highp float;

uniform sampler2D tAo;
uniform vec2 uHalfTexel;

varying vec2 vUv;

${SHARED_GLSL_UTILS}

void main() {
  vec4 center = texture2D(tAo, vUv);
  float zC = unpackDepth16(center.gb);
  if (zC >= AO_MAX_DEPTH * 0.96) {
    gl_FragColor = center;
    return;
  }

  float depthTol = max(zC * 0.032, 0.012);
  float aoSum = center.r * 4.0;
  float wSum = 4.0;

  for (int dy = -1; dy <= 1; dy++) {
    for (int dx = -1; dx <= 1; dx++) {
      if (dx == 0 && dy == 0) continue;
      vec2 sUv = clamp(vUv + vec2(float(dx), float(dy)) * uHalfTexel, vec2(0.001), vec2(0.999));
      vec4 s = texture2D(tAo, sUv);
      float zS = unpackDepth16(s.gb);
      float relDz = abs(zS - zC) / depthTol;
      float wSpat = (dx == 0 || dy == 0) ? 2.0 : 1.0;
      float w = wSpat * exp(-relDz * relDz * 2.5);
      aoSum += s.r * w;
      wSum += w;
    }
  }

  gl_FragColor = vec4(aoSum / max(wSum, 1e-4), center.gb, 1.0);
}
`;

// Pass 2A: Half-Res Linear HDR Sunlit Bloom / Foliage Halation Bright-Pass
const BLOOM_EXTRACT_FRAGMENT = /* glsl */ `
precision highp float;
uniform sampler2D tDiffuse;
uniform float uThreshold;
uniform float uKnee;
varying vec2 vUv;

void main() {
  vec3 c = texture2D(tDiffuse, vUv).rgb;
  if (!(c.r >= 0.0 && c.g >= 0.0 && c.b >= 0.0)) c = vec3(0.0);
  float br = max(c.r, max(c.g, c.b));
  float soft = clamp(br - uThreshold + uKnee, 0.0, 2.0 * uKnee);
  soft = (soft * soft) / max(4.0 * uKnee, 1e-5);
  float contrib = max(soft, br - uThreshold) / max(br, 1e-4);
  // Smooth firefly clamp keeps bloom silky & organic on sunlit leaves and sky peeks
  vec3 outCol = min(c * contrib, vec3(4.5));
  gl_FragColor = vec4(outCol, 1.0);
}
`;

// Pass 2B & 2C: Separable 9-tap Gaussian Blur for Half-Res Soft Bloom
const BLOOM_BLUR_FRAGMENT = /* glsl */ `
precision highp float;
uniform sampler2D tDiffuse;
uniform vec2 uTexelStep;
varying vec2 vUv;

void main() {
  vec3 sum = texture2D(tDiffuse, vUv).rgb * 0.227027;
  sum += texture2D(tDiffuse, clamp(vUv + uTexelStep * 1.384615, vec2(0.001), vec2(0.999))).rgb * 0.316216;
  sum += texture2D(tDiffuse, clamp(vUv - uTexelStep * 1.384615, vec2(0.001), vec2(0.999))).rgb * 0.316216;
  sum += texture2D(tDiffuse, clamp(vUv + uTexelStep * 3.230769, vec2(0.001), vec2(0.999))).rgb * 0.070270;
  sum += texture2D(tDiffuse, clamp(vUv - uTexelStep * 3.230769, vec2(0.001), vec2(0.999))).rgb * 0.070270;
  gl_FragColor = vec4(sum, 1.0);
}
`;

// Pass 3A: Half-Res IGN-Jittered Circular Bokeh Gather (early-outs on sharp hero plane!)
const DOF_GATHER_FRAGMENT = /* glsl */ `
precision highp float;

uniform sampler2D tDiffuse;
uniform sampler2D tDepth;
uniform vec2 uHalfTexel;
uniform float uNear;
uniform float uFar;
uniform float uFocusDist;
uniform float uDofStrength;

varying vec2 vUv;

${SHARED_GLSL_UTILS}

void main() {
  vec3 centerCol = texture2D(tDiffuse, vUv).rgb;
  if (!(centerCol.r >= 0.0 && centerCol.g >= 0.0 && centerCol.b >= 0.0)) centerCol = vec3(0.0);

  float rawDepth = texture2D(tDepth, vUv).r;
  float zC = (rawDepth >= 0.99985) ? uFar : linearizeDepth(rawDepth, uNear, uFar);
  float cocNorm = computeBgCoc(zC, uFocusDist);

  // Zero-cost fast path for sharp hero bush & robot pixels
  if (cocNorm <= 0.01) {
    gl_FragColor = vec4(centerCol, 0.0);
    return;
  }

  float focalEnd = uFocusDist + max(0.16, uFocusDist * 0.30);
  // Up to ~9.5 half-res px (= ~19 full-res px) circular bokeh radius for lush DSLR background blur
  float cocHalfPx = cocNorm * clamp(uDofStrength, 0.0, 1.0) * 9.5;
  if (cocHalfPx <= 0.30) {
    gl_FragColor = vec4(centerCol, cocNorm);
    return;
  }

  float baseAngle = ign(gl_FragCoord.xy) * 6.2831853;
  float radJit = (ign(gl_FragCoord.xy + vec2(31.7, 17.3)) - 0.5) * 0.42;

  float cLuma = dot(centerCol, vec3(0.2126, 0.7152, 0.0722));
  float cWeight = 1.0 + smoothstep(0.70, 2.1, cLuma) * 0.45 * cocNorm;
  vec3 acc = centerCol * cWeight;
  float wSum = cWeight;

  for (int i = 0; i < 16; i++) {
    float fi = float(i);
    float r = sqrt(clamp((fi + 0.5 + radJit) / 16.0, 0.02, 1.0));
    float theta = fi * 2.39996323 + baseAngle;
    vec2 offset = vec2(cos(theta), sin(theta)) * (r * cocHalfPx) * uHalfTexel;
    vec2 sUv = clamp(vUv + offset, vec2(0.002), vec2(0.998));

    float sRaw = texture2D(tDepth, sUv).r;
    float sDepth = (sRaw >= 0.99985) ? uFar : linearizeDepth(sRaw, uNear, uFar);

    // Strictly reject sharp foreground hero silhouettes from bleeding into background bokeh
    float bgGate = smoothstep(focalEnd - 0.04, focalEnd + 0.14, sDepth);
    if (bgGate > 0.002) {
      vec3 sCol = texture2D(tDiffuse, sUv).rgb;
      if (!(sCol.r >= 0.0 && sCol.g >= 0.0 && sCol.b >= 0.0)) sCol = centerCol;
      float sLuma = dot(sCol, vec3(0.2126, 0.7152, 0.0722));
      // Sunlit canopy gaps & specular highlights bloom into soft circular optical bokeh discs
      float hiBoost = 1.0 + smoothstep(0.65, 2.0, sLuma) * 0.55 * cocNorm;
      float w = bgGate * hiBoost * (1.0 - 0.18 * r * r);
      acc += sCol * w;
      wSum += w;
    }
  }

  gl_FragColor = vec4(acc / max(wSum, 1e-4), cocNorm);
}
`;

// Pass 3B: Half-Res CoC-Gated 5-Tap Tent Smoothing Pass (turns IGN bokeh into glass-creamy discs)
const DOF_SMOOTH_FRAGMENT = /* glsl */ `
precision highp float;

uniform sampler2D tDof;
uniform vec2 uHalfTexel;

varying vec2 vUv;

void main() {
  vec4 c = texture2D(tDof, vUv);
  if (c.a <= 0.015) {
    gl_FragColor = c;
    return;
  }

  vec2 stepUv = uHalfTexel * 0.85;
  vec4 n0 = texture2D(tDof, clamp(vUv + vec2( stepUv.x,  stepUv.y), vec2(0.002), vec2(0.998)));
  vec4 n1 = texture2D(tDof, clamp(vUv + vec2(-stepUv.x,  stepUv.y), vec2(0.002), vec2(0.998)));
  vec4 n2 = texture2D(tDof, clamp(vUv + vec2( stepUv.x, -stepUv.y), vec2(0.002), vec2(0.998)));
  vec4 n3 = texture2D(tDof, clamp(vUv + vec2(-stepUv.x, -stepUv.y), vec2(0.002), vec2(0.998)));

  float w0 = smoothstep(0.02, 0.16, n0.a);
  float w1 = smoothstep(0.02, 0.16, n1.a);
  float w2 = smoothstep(0.02, 0.16, n2.a);
  float w3 = smoothstep(0.02, 0.16, n3.a);

  vec3 acc = c.rgb * 1.5 + n0.rgb * w0 + n1.rgb * w1 + n2.rgb * w2 + n3.rgb * w3;
  float wSum = 1.5 + w0 + w1 + w2 + w3;

  gl_FragColor = vec4(acc / max(wSum, 1e-4), c.a);
}
`;

// Pass 4: Full-Res Loop-Free Composite — Edge-Preserving Bilateral GTAO Upsample +
//         Exact-Silhouette Bokeh Blend + Soft Bloom + DSLR AgX Photographic Color Science
const COMPOSITE_FRAGMENT = /* glsl */ `
precision highp float;

uniform sampler2D tDiffuse;
uniform sampler2D tDepth;
uniform sampler2D tAo;
uniform sampler2D tDof;
uniform sampler2D tBloom;
uniform vec2 uHalfRes;
uniform vec2 uHalfTexel;
uniform float uNear;
uniform float uFar;
uniform float uFocusDist;
uniform float uAoStrength;
uniform float uBloomStrength;
uniform float uDofEnabled;
uniform float uDofStrength;
uniform float uExposure;
uniform float uUseAgx;

varying vec2 vUv;

${SHARED_GLSL_UTILS}

// Troy Sobotka's Blender AgX default contrast 6th-order polynomial approximation
vec3 agxDefaultContrastApprox(vec3 x) {
  vec3 x2 = x * x;
  vec3 x4 = x2 * x2;
  return 15.5 * x4 * x2
       - 40.14 * x4 * x
       + 31.96 * x4
       - 6.868 * x2 * x
       + 0.4298 * x2
       + 0.1191 * x
       - 0.00232;
}

// DSLR Photographic Color Science matching natural sunlit raspberry photography:
// - Vibrant electric magenta-crimson berry response (zero orange/pink washout; preserves peach & wood)
// - Sunlit golden-lime young foliage highlights (preserves matte teal Amazing Hand)
// - Rich cool-emerald deep canopy shadows (eliminates flat muddy grey-green)
// - Smooth filmic S-curve with anchored deep toe & silky highlight rolloff
vec3 applyDslrColorScience(vec3 col) {
  // 1. Anchored deep black toe + gentle photographic S-curve (rich shadows + luminous sunlit leaves)
  col = clamp((col - vec3(0.016)) / 0.984, 0.0, 1.0);
  vec3 sCurve = col * col * (3.0 - 2.0 * col);
  col = mix(col, sCurve, 0.24);
  col = pow(max(col, vec3(0.0)), vec3(1.06));

  float maxC = max(col.r, max(col.g, col.b));
  float minC = min(col.r, min(col.g, col.b));
  float sat = (maxC - minC) / max(maxC, 1e-4);
  float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));

  // 2. Electric magenta-crimson ripe berry response (counteracts AgX red->salmon drift;
  //    strictly isolated from warm peach-apricot berries, wood posts, and soil mulch)
  float redDom = smoothstep(0.18, 0.46, col.r - max(col.g, col.b * 0.92));
  float notOrangeOrPeach = smoothstep(0.06, 0.30, col.r - col.g * 1.55);
  float berryMask = redDom * notOrangeOrPeach * smoothstep(0.32, 0.62, sat);
  col.r *= 1.0 + 0.09 * berryMask;
  col.g *= 1.0 - 0.16 * berryMask;
  col.b += col.r * 0.055 * berryMask;

  // 3. Natural foliage tonal split: golden-lime sunlit tips vs. rich cool-emerald canopy shadows
  //    (strictly excludes matte teal TPU where B approaches G)
  float greenDom = smoothstep(0.03, 0.15, col.g - col.b * 1.15)
                 * smoothstep(-0.02, 0.08, col.g - col.r * 0.88);
  float foliageMask = greenDom * smoothstep(0.16, 0.42, sat);

  float leafHighlight = smoothstep(0.28, 0.68, luma) * foliageMask;
  col.r += col.g * 0.038 * leafHighlight;
  col.g *= 1.0 + 0.045 * leafHighlight;
  col.b *= 1.0 - 0.06 * leafHighlight;

  float leafShadow = (1.0 - smoothstep(0.06, 0.32, luma)) * foliageMask;
  col.r *= 1.0 - 0.20 * leafShadow;
  col.g *= 1.0 - 0.04 * leafShadow;
  col.b += col.g * 0.085 * leafShadow;

  // 4. Highlight-protected natural photographic vibrance (keeps sunlit sky & specular edges silky)
  float postLuma = dot(col, vec3(0.2126, 0.7152, 0.0722));
  float hiProtect = 1.0 - smoothstep(0.74, 0.98, postLuma) * 0.55;
  float vib = 1.0 + (0.14 + 0.10 * (1.0 - sat)) * hiProtect;
  col = mix(vec3(postLuma), col, vib);

  return clamp(col, 0.0, 1.0);
}

// Blender-grade AgX Tone Mapping + DSLR Photographic Color Science (returns display sRGB [0..1])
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

  col = max(col, vec3(0.0));
  col = agxMat * col;
  col = max(col, vec3(1e-6));
  col = clamp(log2(col), minEv, maxEv);
  col = (col - minEv) / (maxEv - minEv);
  col = agxDefaultContrastApprox(col);
  col = agxMatInv * col;
  col = clamp(col, 0.0, 1.0);

  return applyDslrColorScience(col);
}

vec3 linearToSRGB(vec3 c) {
  c = max(c, vec3(0.0));
  vec3 lo = c * 12.92;
  vec3 hi = 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055;
  return mix(lo, hi, step(vec3(0.0031308), c));
}

// ACES Filmic (Narkowicz) + exact sRGB transfer for comparison mode
vec3 acesToneMapSRGB(vec3 x) {
  const float a = 2.51;
  const float b = 0.03;
  const float c = 2.43;
  const float d = 0.59;
  const float e = 0.14;
  vec3 mapped = clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
  return linearToSRGB(mapped);
}

// 4-tap edge-preserving depth-aware bilateral upsample from half-res NearestFilter GTAO target
float sampleBilateralAo(vec2 uv, float zC) {
  vec2 halfCoord = uv * uHalfRes - 0.5;
  vec2 baseCell = floor(halfCoord);
  vec2 f = clamp(halfCoord - baseCell, 0.0, 1.0);

  vec2 uv00 = clamp((baseCell + vec2(0.5, 0.5)) * uHalfTexel, vec2(0.001), vec2(0.999));
  vec2 uv10 = clamp((baseCell + vec2(1.5, 0.5)) * uHalfTexel, vec2(0.001), vec2(0.999));
  vec2 uv01 = clamp((baseCell + vec2(0.5, 1.5)) * uHalfTexel, vec2(0.001), vec2(0.999));
  vec2 uv11 = clamp((baseCell + vec2(1.5, 1.5)) * uHalfTexel, vec2(0.001), vec2(0.999));

  vec4 s00 = texture2D(tAo, uv00);
  vec4 s10 = texture2D(tAo, uv10);
  vec4 s01 = texture2D(tAo, uv01);
  vec4 s11 = texture2D(tAo, uv11);

  float depthTol = max(zC * 0.030, 0.010);
  float d00 = abs(unpackDepth16(s00.gb) - zC) / depthTol;
  float d10 = abs(unpackDepth16(s10.gb) - zC) / depthTol;
  float d01 = abs(unpackDepth16(s01.gb) - zC) / depthTol;
  float d11 = abs(unpackDepth16(s11.gb) - zC) / depthTol;

  float w00 = (1.0 - f.x) * (1.0 - f.y) * exp(-d00 * d00 * 3.0);
  float w10 = f.x * (1.0 - f.y) * exp(-d10 * d10 * 3.0);
  float w01 = (1.0 - f.x) * f.y * exp(-d01 * d01 * 3.0);
  float w11 = f.x * f.y * exp(-d11 * d11 * 3.0);

  float wSum = w00 + w10 + w01 + w11;
  if (wSum > 1e-4) {
    return (s00.r * w00 + s10.r * w10 + s01.r * w01 + s11.r * w11) / wSum;
  }

  // Fallback on thin 1px silhouettes: pick whichever of the 4 half-res texels is closest in depth
  float bestD = d00;
  float bestAo = s00.r;
  if (d10 < bestD) { bestD = d10; bestAo = s10.r; }
  if (d01 < bestD) { bestD = d01; bestAo = s01.r; }
  if (d11 < bestD) { bestAo = s11.r; }
  return bestAo;
}

void main() {
  vec3 color = texture2D(tDiffuse, vUv).rgb;
  if (!(color.r >= 0.0 && color.g >= 0.0 && color.b >= 0.0)) color = vec3(0.0);

  float rawDepth = texture2D(tDepth, vUv).r;
  bool isSky = rawDepth >= 0.99985;
  float zC = isSky ? uFar : linearizeDepth(rawDepth, uNear, uFar);

  // 1. Edge-preserving half-res GTAO upsample + Jimenez multi-bounce colored contact shadows
  if (uAoStrength > 0.005 && !isSky && zC < 20.0) {
    float aoRaw = sampleBilateralAo(vUv, zC);
    float aoFactor = clamp(mix(1.0, aoRaw, clamp(uAoStrength * 1.18, 0.0, 1.38)), 0.20, 1.0);

    // Multi-bounce colored AO keeps berry crevices deep ruby-crimson and leaf pockets rich cool-emerald
    vec3 albedoApprox = clamp(color / max(max(color.r, max(color.g, color.b)), 0.35), 0.0, 1.0);
    vec3 a =  2.0404 * albedoApprox - 0.3324;
    vec3 b = -4.7951 * albedoApprox + 0.6417;
    vec3 c =  2.7552 * albedoApprox + 0.6903;
    vec3 multiBounce = max(vec3(aoFactor), ((aoFactor * a + b) * aoFactor + c) * aoFactor);

    float greenBias = smoothstep(0.02, 0.16, albedoApprox.g - max(albedoApprox.r, albedoApprox.b));
    vec3 emeraldShadow = mix(vec3(1.0), vec3(0.84, 0.96, 0.90), (1.0 - aoFactor) * greenBias * 0.65);
    color *= mix(vec3(aoFactor), multiBounce, 0.36) * emeraldShadow;
  }

  // 2. Creamy Cinematic Background Bokeh Blend (full-res depth silhouette prevents foreground bleed)
  float cocFull = 0.0;
  if (uDofEnabled > 0.5 && uDofStrength > 0.005) {
    cocFull = computeBgCoc(zC, uFocusDist);
    float dofMix = smoothstep(0.02, 0.26, cocFull) * clamp(uDofStrength * 1.15, 0.0, 1.0);
    if (dofMix > 0.001) {
      vec4 dofSample = texture2D(tDof, vUv);
      // Guard boundary pixels where half-res sample touched foreground hero plane
      float validBg = smoothstep(0.05, 0.24, dofSample.a);
      color = mix(color, dofSample.rgb, dofMix * validBg);
    }
  }

  // 3. Soft Linear HDR Sunlit Bloom / Foliage Halation
  if (uBloomStrength > 0.001) {
    vec3 bloom = texture2D(tBloom, vUv).rgb;
    color += bloom * uBloomStrength;
  }

  // 4. Photographic Exposure + Blender AgX / ACES Tone Mapping & Color Science
  color *= uExposure;
  vec3 displayCol = (uUseAgx > 0.5) ? agxToneMap(color) : acesToneMapSRGB(color);

  // Ultra-subtle natural lens vignette for photographic depth
  vec2 centered = (vUv - 0.5) * 2.0;
  float vig = 1.0 - dot(centered, centered) * 0.042;
  displayCol *= clamp(vig, 0.88, 1.0);

  // Pack smooth in-focus sharpness mask into alpha so CAS sharpens ONLY sharp hero pixels
  float focusMask = isSky
    ? 0.0
    : ((uDofEnabled > 0.5 && uDofStrength > 0.005)
        ? (1.0 - smoothstep(0.02, 0.18, cocFull))
        : 1.0);

  gl_FragColor = vec4(displayCol, focusMask);
}
`;

// Pass 5: Focus-Gated AMD FidelityFX CAS (Zero Halos) + Subtle Organic Photographic Micro-Grain
const CAS_FRAGMENT = /* glsl */ `
precision highp float;
uniform sampler2D tDiffuse;
uniform vec2 uTexelSize;
uniform float uSharpness;
uniform float uGrainSeed;
varying vec2 vUv;

float ignGrain(vec2 p) {
  vec3 magic = vec3(0.06711056, 0.00583715, 52.9829189);
  return fract(magic.z * fract(dot(p, magic.xy)));
}

void main() {
  vec4 eS = texture2D(tDiffuse, vUv);
  vec3 e = eS.rgb;
  float focusMask = eS.a;

  vec3 finalCol = e;

  // Apply AMD FidelityFX CAS strictly to sharp in-focus hero pixels (skips sky & blurred bokeh)
  if (uSharpness > 0.001 && focusMask > 0.015) {
    vec4 bS = texture2D(tDiffuse, clamp(vUv + vec2(0.0, uTexelSize.y), vec2(0.001), vec2(0.999)));
    vec4 dS = texture2D(tDiffuse, clamp(vUv + vec2(-uTexelSize.x, 0.0), vec2(0.001), vec2(0.999)));
    vec4 fS = texture2D(tDiffuse, clamp(vUv + vec2(uTexelSize.x, 0.0), vec2(0.001), vec2(0.999)));
    vec4 hS = texture2D(tDiffuse, clamp(vUv + vec2(0.0, -uTexelSize.y), vec2(0.001), vec2(0.999)));

    vec3 b = bS.rgb;
    vec3 d = dS.rgb;
    vec3 f = fS.rgb;
    vec3 h = hS.rgb;

    // Taper sharpening across sharp-vs-bokeh 1px silhouettes so edges stay crisp with ZERO halos
    float minNbFocus = min(min(bS.a, dS.a), min(fS.a, hS.a));
    float avgNbFocus = 0.25 * (bS.a + dS.a + fS.a + hS.a);
    float edgeMask = focusMask * mix(minNbFocus, avgNbFocus, 0.30);

    vec3 mn = min(min(min(b, d), min(f, h)), e);
    vec3 mx = max(max(max(b, d), max(f, h)), e);

    vec3 amp = clamp(min(mn, 2.0 - mx) / max(mx, vec3(1e-4)), 0.0, 1.0);
    amp = sqrt(amp);

    float peak = -1.0 / mix(8.0, 5.0, clamp(uSharpness, 0.0, 1.0));
    vec3 w = amp * peak;
    vec3 sharpened = clamp((e + (b + d + f + h) * w) / (1.0 + 4.0 * w), 0.0, 1.0);
    finalCol = mix(e, sharpened, edgeMask);
  }

  // Subtle organic DSLR micro-grain (~0.008) applied AFTER CAS so grain is never amplified:
  // breaks up smooth CG plastic/TPU/sky gradients without introducing visible noise
  float gLuma = dot(finalCol, vec3(0.2126, 0.7152, 0.0722));
  float grainEnv = smoothstep(0.02, 0.18, gLuma) * (1.0 - smoothstep(0.78, 0.98, gLuma) * 0.55);
  vec2 gPx = gl_FragCoord.xy + vec2(uGrainSeed * 17.31, uGrainSeed * 31.17);
  float triGrain = ignGrain(gPx) + ignGrain(gPx + vec2(19.37, 41.83)) - 1.0;
  float chromaVar = (ignGrain(gPx + vec2(7.13, 23.91)) - 0.5) * 0.26;
  vec3 grainDelta = vec3(triGrain + chromaVar, triGrain, triGrain - chromaVar * 0.85) * (0.0082 * grainEnv);
  finalCol = clamp(finalCol + grainDelta, 0.0, 1.0);

  gl_FragColor = vec4(finalCol, 1.0);
}
`;

/**
 * WebGL2 Real-Time GPU Photorealism Post-Processing Pipeline (Iteration 2):
 *   HDR HalfFloat Scene Render (+ DepthTexture)
 *     -> Half-Res Multi-Directional Horizon GTAO + 3x3 Bilateral Spatial Denoise
 *     -> Half-Res Sunlit HDR Bloom Extract + Separable 9-Tap Gaussian Blur
 *     -> Half-Res IGN-Jittered Circular Bokeh Gather + CoC-Gated Tent Smooth
 *     -> Full-Res Loop-Free Composite: 4-Tap Edge-Preserving Bilateral GTAO Upsample +
 *        Multi-Bounce Colored Contact Shadows + Exact-Edge Bokeh Blend + Bloom +
 *        DSLR AgX Photographic Color Science
 *     -> Focus-Gated AMD FidelityFX CAS (Zero Halos) + Subtle Organic DSLR Micro-Grain
 */
export class PostFXPipeline {
  private config: PostFXConfig;
  private width = 1;
  private height = 1;
  private halfWidth = 1;
  private halfHeight = 1;
  private useHalfFloat: boolean;
  private frameCounter = 0;

  private hdrTarget: THREE.WebGLRenderTarget;
  private aoTargetA: THREE.WebGLRenderTarget;
  private aoTargetB: THREE.WebGLRenderTarget;
  private bloomTargetA: THREE.WebGLRenderTarget;
  private bloomTargetB: THREE.WebGLRenderTarget;
  private dofTargetA: THREE.WebGLRenderTarget;
  private dofTargetB: THREE.WebGLRenderTarget;
  private gradedTarget: THREE.WebGLRenderTarget;

  private readonly quadScene: THREE.Scene;
  private readonly quadCamera: THREE.OrthographicCamera;
  private readonly quadMesh: THREE.Mesh;

  private readonly gtaoMat: THREE.ShaderMaterial;
  private readonly gtaoDenoiseMat: THREE.ShaderMaterial;
  private readonly bloomExtractMat: THREE.ShaderMaterial;
  private readonly bloomBlurMat: THREE.ShaderMaterial;
  private readonly dofGatherMat: THREE.ShaderMaterial;
  private readonly dofSmoothMat: THREE.ShaderMaterial;
  private readonly compositeMat: THREE.ShaderMaterial;
  private readonly casMat: THREE.ShaderMaterial;

  private readonly _drawSize = new THREE.Vector2();

  constructor(
    renderer: THREE.WebGLRenderer,
    width: number,
    height: number,
    initialConfig?: Partial<PostFXConfig>,
  ) {
    this.config = { ...DEFAULT_POST_FX_CONFIG, ...initialConfig };
    this.width = Math.max(1, Math.round(width));
    this.height = Math.max(1, Math.round(height));
    this.halfWidth = Math.max(1, this.width >> 1);
    this.halfHeight = Math.max(1, this.height >> 1);

    // Check WebGL2 / half-float render target support cleanly
    const isWebGL2 = renderer.capabilities.isWebGL2;
    const extHalfFloat =
      isWebGL2 &&
      Boolean(
        renderer.extensions.get('EXT_color_buffer_float') ||
          renderer.extensions.get('EXT_color_buffer_half_float'),
      );
    this.useHalfFloat = extHalfFloat;

    this.hdrTarget = this.createHdrTarget(this.width, this.height);
    this.aoTargetA = this.createAoTarget(this.halfWidth, this.halfHeight);
    this.aoTargetB = this.createAoTarget(this.halfWidth, this.halfHeight);
    this.bloomTargetA = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.bloomTargetB = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.dofTargetA = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.dofTargetB = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.gradedTarget = this.createGradedTarget(this.width, this.height);

    this.quadCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.quadScene = new THREE.Scene();

    const baseQuadMatOpts = {
      vertexShader: FULLSCREEN_VERTEX_SHADER,
      depthTest: false,
      depthWrite: false,
      blending: THREE.NoBlending,
    };

    this.gtaoMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: GTAO_FRAGMENT,
      uniforms: {
        tDepth: { value: this.hdrTarget.depthTexture },
        uFullTexel: { value: new THREE.Vector2(1 / this.width, 1 / this.height) },
        uProjScale: { value: new THREE.Vector2(0.68, 0.384) },
        uNear: { value: 0.03 },
        uFar: { value: 120.0 },
      },
    });

    this.gtaoDenoiseMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: GTAO_DENOISE_FRAGMENT,
      uniforms: {
        tAo: { value: this.aoTargetA.texture },
        uHalfTexel: { value: new THREE.Vector2(1 / this.halfWidth, 1 / this.halfHeight) },
      },
    });

    this.bloomExtractMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: BLOOM_EXTRACT_FRAGMENT,
      uniforms: {
        tDiffuse: { value: this.hdrTarget.texture },
        uThreshold: { value: 1.12 },
        uKnee: { value: 0.48 },
      },
    });

    this.bloomBlurMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: BLOOM_BLUR_FRAGMENT,
      uniforms: {
        tDiffuse: { value: null },
        uTexelStep: { value: new THREE.Vector2(1.85 / this.halfWidth, 0) },
      },
    });

    this.dofGatherMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: DOF_GATHER_FRAGMENT,
      uniforms: {
        tDiffuse: { value: this.hdrTarget.texture },
        tDepth: { value: this.hdrTarget.depthTexture },
        uHalfTexel: { value: new THREE.Vector2(1 / this.halfWidth, 1 / this.halfHeight) },
        uNear: { value: 0.03 },
        uFar: { value: 120.0 },
        uFocusDist: { value: 1.5 },
        uDofStrength: { value: this.config.viewportDofStrength },
      },
    });

    this.dofSmoothMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: DOF_SMOOTH_FRAGMENT,
      uniforms: {
        tDof: { value: this.dofTargetA.texture },
        uHalfTexel: { value: new THREE.Vector2(1 / this.halfWidth, 1 / this.halfHeight) },
      },
    });

    this.compositeMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: COMPOSITE_FRAGMENT,
      uniforms: {
        tDiffuse: { value: this.hdrTarget.texture },
        tDepth: { value: this.hdrTarget.depthTexture },
        tAo: { value: this.aoTargetB.texture },
        tDof: { value: this.dofTargetB.texture },
        tBloom: { value: this.bloomTargetA.texture },
        uHalfRes: { value: new THREE.Vector2(this.halfWidth, this.halfHeight) },
        uHalfTexel: { value: new THREE.Vector2(1 / this.halfWidth, 1 / this.halfHeight) },
        uNear: { value: 0.03 },
        uFar: { value: 120.0 },
        uFocusDist: { value: 1.5 },
        uAoStrength: { value: this.config.aoStrength },
        uBloomStrength: { value: this.config.bloomStrength },
        uDofEnabled: { value: this.config.viewportDof ? 1.0 : 0.0 },
        uDofStrength: { value: this.config.viewportDofStrength },
        uExposure: { value: this.config.exposure },
        uUseAgx: { value: this.config.toneMapping === 'agx' ? 1.0 : 0.0 },
      },
    });

    this.casMat = new THREE.ShaderMaterial({
      ...baseQuadMatOpts,
      fragmentShader: CAS_FRAGMENT,
      uniforms: {
        tDiffuse: { value: this.gradedTarget.texture },
        uTexelSize: { value: new THREE.Vector2(1 / this.width, 1 / this.height) },
        uSharpness: { value: this.config.casSharpness },
        uGrainSeed: { value: 0.0 },
      },
    });

    this.quadMesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.compositeMat);
    this.quadMesh.frustumCulled = false;
    this.quadScene.add(this.quadMesh);
  }

  private createHdrTarget(w: number, h: number): THREE.WebGLRenderTarget {
    const depthTexture = new THREE.DepthTexture(w, h);
    depthTexture.format = THREE.DepthFormat;
    depthTexture.type = THREE.UnsignedIntType;
    depthTexture.minFilter = THREE.NearestFilter;
    depthTexture.magFilter = THREE.NearestFilter;

    return new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      type: this.useHalfFloat ? THREE.HalfFloatType : THREE.UnsignedByteType,
      depthBuffer: true,
      stencilBuffer: false,
      depthTexture,
    });
  }

  private createAoTarget(w: number, h: number): THREE.WebGLRenderTarget {
    return new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      depthBuffer: false,
      stencilBuffer: false,
    });
  }

  private createHalfHdrTarget(w: number, h: number): THREE.WebGLRenderTarget {
    return new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      type: this.useHalfFloat ? THREE.HalfFloatType : THREE.UnsignedByteType,
      depthBuffer: false,
      stencilBuffer: false,
    });
  }

  private createGradedTarget(w: number, h: number): THREE.WebGLRenderTarget {
    return new THREE.WebGLRenderTarget(w, h, {
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      depthBuffer: false,
      stencilBuffer: false,
    });
  }

  public getConfig(): PostFXConfig {
    return { ...this.config };
  }

  public setConfig(patch: Partial<PostFXConfig>): void {
    this.config = { ...this.config, ...patch };
  }

  public setSize(width: number, height: number): void {
    const w = Math.max(1, Math.round(width));
    const h = Math.max(1, Math.round(height));
    if (w === this.width && h === this.height) return;

    this.width = w;
    this.height = h;
    this.halfWidth = Math.max(1, w >> 1);
    this.halfHeight = Math.max(1, h >> 1);

    this.hdrTarget.dispose();
    this.aoTargetA.dispose();
    this.aoTargetB.dispose();
    this.bloomTargetA.dispose();
    this.bloomTargetB.dispose();
    this.dofTargetA.dispose();
    this.dofTargetB.dispose();
    this.gradedTarget.dispose();

    this.hdrTarget = this.createHdrTarget(w, h);
    this.aoTargetA = this.createAoTarget(this.halfWidth, this.halfHeight);
    this.aoTargetB = this.createAoTarget(this.halfWidth, this.halfHeight);
    this.bloomTargetA = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.bloomTargetB = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.dofTargetA = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.dofTargetB = this.createHalfHdrTarget(this.halfWidth, this.halfHeight);
    this.gradedTarget = this.createGradedTarget(w, h);

    const invW = 1 / w;
    const invH = 1 / h;
    const invHalfW = 1 / this.halfWidth;
    const invHalfH = 1 / this.halfHeight;

    this.gtaoMat.uniforms.tDepth.value = this.hdrTarget.depthTexture;
    this.gtaoMat.uniforms.uFullTexel.value.set(invW, invH);

    this.gtaoDenoiseMat.uniforms.tAo.value = this.aoTargetA.texture;
    this.gtaoDenoiseMat.uniforms.uHalfTexel.value.set(invHalfW, invHalfH);

    this.bloomExtractMat.uniforms.tDiffuse.value = this.hdrTarget.texture;

    this.dofGatherMat.uniforms.tDiffuse.value = this.hdrTarget.texture;
    this.dofGatherMat.uniforms.tDepth.value = this.hdrTarget.depthTexture;
    this.dofGatherMat.uniforms.uHalfTexel.value.set(invHalfW, invHalfH);

    this.dofSmoothMat.uniforms.tDof.value = this.dofTargetA.texture;
    this.dofSmoothMat.uniforms.uHalfTexel.value.set(invHalfW, invHalfH);

    this.compositeMat.uniforms.tDiffuse.value = this.hdrTarget.texture;
    this.compositeMat.uniforms.tDepth.value = this.hdrTarget.depthTexture;
    this.compositeMat.uniforms.tAo.value = this.aoTargetB.texture;
    this.compositeMat.uniforms.tDof.value = this.dofTargetB.texture;
    this.compositeMat.uniforms.tBloom.value = this.bloomTargetA.texture;
    this.compositeMat.uniforms.uHalfRes.value.set(this.halfWidth, this.halfHeight);
    this.compositeMat.uniforms.uHalfTexel.value.set(invHalfW, invHalfH);

    this.casMat.uniforms.tDiffuse.value = this.gradedTarget.texture;
    this.casMat.uniforms.uTexelSize.value.set(invW, invH);
  }

  public render(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    camera: THREE.PerspectiveCamera,
    focusDistanceM: number,
    exposureOverride?: number,
  ): void {
    if (!this.config.enabled) {
      renderer.setRenderTarget(null);
      renderer.render(scene, camera);
      return;
    }

    // Match actual drawing buffer pixel dimensions cleanly without per-frame allocations
    renderer.getDrawingBufferSize(this._drawSize);
    if (this._drawSize.x > 0 && this._drawSize.y > 0) {
      this.setSize(this._drawSize.x, this._drawSize.y);
    }

    const prevToneMapping = renderer.toneMapping;
    const prevAutoClear = renderer.autoClear;
    const clampedFocus = Math.max(0.22, Math.min(8.0, focusDistanceM));

    // 1. Render linear HDR scene + hardware depth into hdrTarget
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.setRenderTarget(this.hdrTarget);
    renderer.clear(true, true, false);
    renderer.render(scene, camera);

    // 2. Half-Res Multi-Directional Horizon GTAO + Bilateral Spatial Denoise
    if (this.config.aoStrength > 0.005) {
      const tanHalfFov = Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5));
      const aspect = camera.aspect > 0 ? camera.aspect : this.width / Math.max(1, this.height);

      this.gtaoMat.uniforms.tDepth.value = this.hdrTarget.depthTexture;
      this.gtaoMat.uniforms.uProjScale.value.set(tanHalfFov * aspect, tanHalfFov);
      this.gtaoMat.uniforms.uNear.value = camera.near;
      this.gtaoMat.uniforms.uFar.value = camera.far;
      this.quadMesh.material = this.gtaoMat;
      renderer.setRenderTarget(this.aoTargetA);
      renderer.render(this.quadScene, this.quadCamera);

      this.gtaoDenoiseMat.uniforms.tAo.value = this.aoTargetA.texture;
      this.quadMesh.material = this.gtaoDenoiseMat;
      renderer.setRenderTarget(this.aoTargetB);
      renderer.render(this.quadScene, this.quadCamera);
    }

    // 3. Half-Res Sunlit HDR Bloom Extract + Separable 9-Tap Gaussian Blur
    if (this.config.bloomStrength > 0.001) {
      this.bloomExtractMat.uniforms.tDiffuse.value = this.hdrTarget.texture;
      this.quadMesh.material = this.bloomExtractMat;
      renderer.setRenderTarget(this.bloomTargetA);
      renderer.render(this.quadScene, this.quadCamera);

      // Horizontal blur -> bloomTargetB
      this.bloomBlurMat.uniforms.tDiffuse.value = this.bloomTargetA.texture;
      this.bloomBlurMat.uniforms.uTexelStep.value.set(1.85 / this.halfWidth, 0);
      this.quadMesh.material = this.bloomBlurMat;
      renderer.setRenderTarget(this.bloomTargetB);
      renderer.render(this.quadScene, this.quadCamera);

      // Vertical blur -> bloomTargetA
      this.bloomBlurMat.uniforms.tDiffuse.value = this.bloomTargetB.texture;
      this.bloomBlurMat.uniforms.uTexelStep.value.set(0, 1.85 / this.halfHeight);
      renderer.setRenderTarget(this.bloomTargetA);
      renderer.render(this.quadScene, this.quadCamera);
    }

    // 4. Half-Res Creamy Background Bokeh DoF (early-outs on sharp hero bush & robot)
    const runDof = this.config.viewportDof && this.config.viewportDofStrength > 0.005;
    if (runDof) {
      this.dofGatherMat.uniforms.tDiffuse.value = this.hdrTarget.texture;
      this.dofGatherMat.uniforms.tDepth.value = this.hdrTarget.depthTexture;
      this.dofGatherMat.uniforms.uNear.value = camera.near;
      this.dofGatherMat.uniforms.uFar.value = camera.far;
      this.dofGatherMat.uniforms.uFocusDist.value = clampedFocus;
      this.dofGatherMat.uniforms.uDofStrength.value = this.config.viewportDofStrength;
      this.quadMesh.material = this.dofGatherMat;
      renderer.setRenderTarget(this.dofTargetA);
      renderer.render(this.quadScene, this.quadCamera);

      this.dofSmoothMat.uniforms.tDof.value = this.dofTargetA.texture;
      this.quadMesh.material = this.dofSmoothMat;
      renderer.setRenderTarget(this.dofTargetB);
      renderer.render(this.quadScene, this.quadCamera);
    }

    // 5. Full-Res Composite (Bilateral GTAO + Exact-Edge Bokeh + Bloom + DSLR AgX/ACES) -> gradedTarget
    const u = this.compositeMat.uniforms;
    u.tDiffuse.value = this.hdrTarget.texture;
    u.tDepth.value = this.hdrTarget.depthTexture;
    u.tAo.value = this.aoTargetB.texture;
    u.tDof.value = this.dofTargetB.texture;
    u.tBloom.value = this.bloomTargetA.texture;
    u.uNear.value = camera.near;
    u.uFar.value = camera.far;
    u.uFocusDist.value = clampedFocus;
    u.uAoStrength.value = this.config.aoStrength;
    u.uBloomStrength.value = this.config.bloomStrength;
    u.uDofEnabled.value = runDof ? 1.0 : 0.0;
    u.uDofStrength.value = this.config.viewportDofStrength;
    u.uExposure.value = exposureOverride ?? this.config.exposure;
    u.uUseAgx.value = this.config.toneMapping === 'agx' ? 1.0 : 0.0;

    this.quadMesh.material = this.compositeMat;
    renderer.setRenderTarget(this.gradedTarget);
    renderer.render(this.quadScene, this.quadCamera);

    // 6. Focus-Gated AMD FidelityFX CAS + Subtle Organic DSLR Micro-Grain -> screen framebuffer
    this.frameCounter = (this.frameCounter + 1) & 63;
    this.casMat.uniforms.tDiffuse.value = this.gradedTarget.texture;
    this.casMat.uniforms.uSharpness.value = this.config.casSharpness;
    this.casMat.uniforms.uGrainSeed.value = this.frameCounter;
    this.quadMesh.material = this.casMat;
    renderer.setRenderTarget(null);
    renderer.render(this.quadScene, this.quadCamera);

    // Restore renderer state cleanly
    renderer.toneMapping = prevToneMapping;
    renderer.autoClear = prevAutoClear;
  }

  public dispose(): void {
    this.hdrTarget.dispose();
    this.aoTargetA.dispose();
    this.aoTargetB.dispose();
    this.bloomTargetA.dispose();
    this.bloomTargetB.dispose();
    this.dofTargetA.dispose();
    this.dofTargetB.dispose();
    this.gradedTarget.dispose();

    this.gtaoMat.dispose();
    this.gtaoDenoiseMat.dispose();
    this.bloomExtractMat.dispose();
    this.bloomBlurMat.dispose();
    this.dofGatherMat.dispose();
    this.dofSmoothMat.dispose();
    this.compositeMat.dispose();
    this.casMat.dispose();
    this.quadMesh.geometry.dispose();
  }
}
