import * as THREE from 'three';

/**
 * Deterministic PRNG (Mulberry32) for reproducible procedural textures & botany.
 */
export function createRng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash2D(ix: number, iy: number, seed: number): number {
  let h = Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041);
  h = (h ^ (h >>> 13)) | 0;
  h = Math.imul(h, 1274126177);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function smoothstep(t: number): number {
  return t * t * (3 - 2 * t);
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function tileNoise2D(x: number, y: number, px: number, py: number, seed: number): number {
  const gx = ((x % px) + px) % px;
  const gy = ((y % py) + py) % py;
  const ix = Math.floor(gx);
  const iy = Math.floor(gy);
  const fx = smoothstep(gx - ix);
  const fy = smoothstep(gy - iy);

  const x1 = (ix + 1) % px;
  const y1 = (iy + 1) % py;

  const v00 = hash2D(ix, iy, seed);
  const v10 = hash2D(x1, iy, seed);
  const v01 = hash2D(ix, y1, seed);
  const v11 = hash2D(x1, y1, seed);

  return lerp(lerp(v00, v10, fx), lerp(v01, v11, fx), fy);
}

function tileFbm(
  u: number,
  v: number,
  basePeriodX: number,
  basePeriodY: number,
  octaves: number,
  seed: number,
): number {
  let value = 0;
  let amp = 0.5;
  let norm = 0;
  let px = basePeriodX;
  let py = basePeriodY;

  for (let i = 0; i < octaves; i++) {
    value += amp * tileNoise2D(u * px, v * py, px, py, seed + i * 97);
    norm += amp;
    amp *= 0.5;
    px *= 2;
    py *= 2;
  }
  return value / norm;
}

function createCanvas(width: number, height: number): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

/**
 * Converts a scalar heightfield [0..1] into a crisp tangent-space normal map CanvasTexture.
 */
function heightFieldToNormalTexture(
  heights: Float32Array,
  width: number,
  height: number,
  strength: number,
  wrap: boolean,
): THREE.CanvasTexture {
  const canvas = createCanvas(width, height);
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(width, height);
  const data = img.data;

  const sample = (x: number, y: number): number => {
    const sx = wrap ? ((x % width) + width) % width : clamp(x, 0, width - 1);
    const sy = wrap ? ((y % height) + height) % height : clamp(y, 0, height - 1);
    return heights[sy * width + sx];
  };

  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const tl = sample(x - 1, y - 1);
      const t = sample(x, y - 1);
      const tr = sample(x + 1, y - 1);
      const l = sample(x - 1, y);
      const r = sample(x + 1, y);
      const bl = sample(x - 1, y + 1);
      const b = sample(x, y + 1);
      const br = sample(x + 1, y + 1);

      const dx = (tr + 2 * r + br - (tl + 2 * l + bl)) * strength;
      const dy = (bl + 2 * b + br - (tl + 2 * t + tr)) * strength;

      let nx = -dx;
      let ny = dy;
      let nz = 1.0;
      const invLen = 1 / Math.sqrt(nx * nx + ny * ny + nz * nz);
      nx *= invLen;
      ny *= invLen;
      nz *= invLen;

      const idx = (y * width + x) * 4;
      data[idx] = Math.round((nx * 0.5 + 0.5) * 255);
      data[idx + 1] = Math.round((ny * 0.5 + 0.5) * 255);
      data[idx + 2] = Math.round((nz * 0.5 + 0.5) * 255);
      data[idx + 3] = 255;
    }
  }

  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.NoColorSpace;
  tex.wrapS = wrap ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  tex.wrapT = wrap ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export interface PlantTextureSet {
  // 1024px deeply pleated doubly-serrated Rubus idaeus leaflet
  leafTopMap: THREE.CanvasTexture;
  leafUndersideMap: THREE.CanvasTexture;
  leafAlphaMap: THREE.CanvasTexture;
  leafNormalMap: THREE.CanvasTexture;
  leafRoughnessMap: THREE.CanvasTexture;

  // Stem & cane fibrous bark (fresh fuzzy sage-green upper stems, woody tan base via vertex colors)
  caneBarkMap: THREE.CanvasTexture;
  caneBarkNormalMap: THREE.CanvasTexture;
  caneBarkRoughnessMap: THREE.CanvasTexture;

  // Velvety matte-waxy drupelet berry skin with fine pubescence
  drupeletMap: THREE.CanvasTexture;
  drupeletNormalMap: THREE.CanvasTexture;
  drupeletRoughnessMap: THREE.CanvasTexture;

  // Creamy-white pithy conical receptacle (torus)
  receptacleMap: THREE.CanvasTexture;
  receptacleNormalMap: THREE.CanvasTexture;
  receptacleRoughnessMap: THREE.CanvasTexture;

  // Starry fuzzy green calyx sepals
  calyxMap: THREE.CanvasTexture;
  calyxNormalMap: THREE.CanvasTexture;

  dispose(): void;
}

/**
 * Generates high-resolution 1024px procedural PBR textures for Rubus idaeus leaflets matching
 * close-up botanical photography:
 * - Crisp doubly-serrated ovate-acuminate silhouette
 * - Deeply corrugated herringbone corduroy pleating between 10 pairs of parallel lateral veins
 * - Rich emerald-to-vibrant leaf green top with fine pale midrib & reticulate venation
 * - Authentic dusty matte sage-silver underside (#7e9676) with raised darker olive veins (zero white blowouts!)
 * - Velvety-matte natural leaf roughness (0.64-0.80, never shiny plastic)
 */
function buildRaspberryLeafTextures(size = 1024): {
  leafTopMap: THREE.CanvasTexture;
  leafUndersideMap: THREE.CanvasTexture;
  leafAlphaMap: THREE.CanvasTexture;
  leafNormalMap: THREE.CanvasTexture;
  leafRoughnessMap: THREE.CanvasTexture;
} {
  const topCanvas = createCanvas(size, size);
  const underCanvas = createCanvas(size, size);
  const alphaCanvas = createCanvas(size, size);
  const roughCanvas = createCanvas(size, size);

  const topCtx = topCanvas.getContext('2d')!;
  const underCtx = underCanvas.getContext('2d')!;
  const alphaCtx = alphaCanvas.getContext('2d')!;
  const roughCtx = roughCanvas.getContext('2d')!;

  const topImg = topCtx.createImageData(size, size);
  const underImg = underCtx.createImageData(size, size);
  const alphaImg = alphaCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);

  const heights = new Float32Array(size * size);

  // 10 pairs of strongly pleated craspedodromous lateral veins angling at ~44 deg toward serrations
  const veinPairCount = 10;
  const lateralVeins: Array<{ v0: number; vEnd: number; side: number; width: number }> = [];
  for (let i = 0; i < veinPairCount; i++) {
    const frac = i / (veinPairCount - 1);
    const v0 = 0.095 + frac * 0.72;
    const vEnd = clamp(v0 + 0.165 + (1 - frac) * 0.065, 0.18, 0.96);
    const width = lerp(0.0072, 0.0032, frac);
    lateralVeins.push({ v0, vEnd, side: 1, width });
    lateralVeins.push({
      v0: clamp(v0 + 0.014, 0.09, 0.86),
      vEnd: clamp(vEnd + 0.012, 0.18, 0.965),
      side: -1,
      width,
    });
  }

  // Subtle natural leaf imperfections (tiny sun-flecks / faint botanical speckles)
  const rng = createRng(41827);
  const microSpots: Array<{ u: number; v: number; r: number; dark: boolean }> = [];
  for (let i = 0; i < 12; i++) {
    microSpots.push({
      u: 0.28 + rng() * 0.44,
      v: 0.2 + rng() * 0.64,
      r: 0.004 + rng() * 0.009,
      dark: rng() > 0.45,
    });
  }

  const leafHalfWidth = (v: number, sideSign: number): number => {
    if (v < 0.055 || v > 0.97) return 0;
    const t = (v - 0.055) / 0.915;

    // Ovate-acuminate Rubus leaflet: broad slightly rounded base, long sharp acuminate apex
    const baseBulge = Math.pow(Math.sin(Math.pow(t, 0.7) * Math.PI), 0.82);
    const acuminatePinch = t > 0.68 ? 1.0 - 0.24 * smoothstep((t - 0.68) / 0.32) : 1.0;
    const baseWidth = 0.36 * baseBulge * acuminatePinch;

    // Sharp doubly-serrated sawtooth margin
    const serrationMask =
      smoothstep(clamp((t - 0.04) / 0.12, 0, 1)) * smoothstep(clamp((0.97 - t) / 0.1, 0, 1));
    const phaseShift = sideSign > 0 ? 0.0 : 0.31;
    const primaryFreq = 12.5;
    const primaryPhase = (t * primaryFreq + phaseShift) % 1.0;
    const primaryTooth =
      primaryPhase < 0.78
        ? Math.pow(primaryPhase / 0.78, 0.8)
        : 1.0 - (primaryPhase - 0.78) / 0.22;

    const secPhase = (t * primaryFreq * 2.0 + phaseShift + 0.16) % 1.0;
    const secTooth = secPhase < 0.72 ? secPhase / 0.72 : 1.0 - (secPhase - 0.72) / 0.28;

    const toothAmp = (0.048 * primaryTooth + 0.018 * secTooth) * serrationMask;
    const organic = (tileNoise2D(v * 6, sideSign > 0 ? 1.2 : 4.7, 16, 16, 991) - 0.5) * 0.01;
    return Math.max(0, baseWidth + toothAmp + organic);
  };

  for (let py = 0; py < size; py++) {
    const v = 1.0 - py / (size - 1);
    for (let px = 0; px < size; px++) {
      const u = px / (size - 1);
      const midribU = 0.5 + Math.sin(v * Math.PI * 1.35) * 0.007;
      const du = u - midribU;
      const absDu = Math.abs(du);
      const sideSign = du >= 0 ? 1 : -1;

      const halfW = leafHalfWidth(v, sideSign);
      const petioleW = v >= 0.01 && v <= 0.095 ? lerp(0.016, 0.01, (v - 0.01) / 0.085) : 0;
      const effectiveW = Math.max(halfW, petioleW);

      const distOutside = absDu - effectiveW;
      const edgePx = 2.0 / size;
      const alpha = clamp(0.5 - distOutside / (edgePx * 1.6), 0, 1);

      const idx = py * size + px;
      const p4 = idx * 4;
      const relSpan = halfW > 0.005 ? clamp(absDu / halfW, 0, 1.2) : 0;

      // 1. Midrib central channel
      const midribHalfW = lerp(0.012, 0.002, clamp(v, 0, 1));
      const midribFactor = clamp(1.0 - absDu / midribHalfW, 0, 1);
      const midribSmooth = midribFactor * midribFactor * (3 - 2 * midribFactor);

      // 2. Deeply corrugated herringbone lateral veins + bold interveinal corduroy pillows
      let lateralVein = 0;
      let nearestVeinDist = 1.0;
      for (let i = 0; i < lateralVeins.length; i++) {
        const lv = lateralVeins[i];
        if (lv.side !== sideSign) continue;
        const s = clamp(relSpan, 0, 1);
        const veinV = lerp(lv.v0, lv.vEnd, Math.pow(s, 0.88)) - Math.sin(s * Math.PI) * 0.012;
        const dv = Math.abs(v - veinV);
        if (dv < nearestVeinDist) nearestVeinDist = dv;
        const taperW = lv.width * lerp(1.0, 0.32, s);
        if (dv < taperW * 2.4 && s < 0.985) {
          const vf = clamp(1.0 - dv / taperW, 0, 1);
          const smoothVf = vf * vf;
          if (smoothVf > lateralVein) lateralVein = smoothVf;
        }
      }

      // Bold raised corduroy pillow ridge between every pair of adjacent lateral veins!
      const ridgeProfile = smoothstep(clamp(nearestVeinDist / 0.036, 0, 1));
      const bladeMask = smoothstep(clamp(relSpan / 0.14, 0, 1)) * (1.0 - smoothstep(clamp((relSpan - 0.86) / 0.14, 0, 1)) * 0.35);

      // 3. Crisp tertiary reticulate quilted cross-veins (rugose raspberry leaf texture!)
      const fbmFine = tileFbm(u, v, 18, 18, 4, 303);
      const fbmCoarse = tileFbm(u, v, 5, 5, 3, 709);
      const netA = Math.abs(Math.sin((u * 46 + v * 32 + fbmCoarse * 3.4) * Math.PI));
      const netB = Math.abs(Math.sin((u * 34 - v * 48 + fbmFine * 2.8) * Math.PI));
      const tertiaryVein = clamp(1.0 - Math.min(netA, netB) * 7.2, 0, 1) * 0.44;
      const quiltBump = Math.sin((u * 46 + v * 32 + fbmCoarse * 3.4) * Math.PI) *
        Math.sin((u * 34 - v * 48 + fbmFine * 2.8) * Math.PI) * 0.04;

      const totalVein = clamp(Math.max(midribSmooth, lateralVein * 0.95, tertiaryVein), 0, 1);

      // Heightfield: strongly corrugated herringbone ridges with deep sunken vein channels!
      const corduroyH = 0.42 + 0.38 * ridgeProfile * bladeMask;
      const veinChannel = midribSmooth * 0.42 + lateralVein * 0.32 + tertiaryVein * 0.11;
      const microGrain = (fbmFine - 0.5) * 0.08 + quiltBump;
      const marginRoll = smoothstep(clamp((relSpan - 0.84) / 0.16, 0, 1)) * 0.12;
      const h = clamp(corduroyH - veinChannel + microGrain - marginRoll, 0.02, 0.98);
      heights[idx] = alpha > 0.02 ? h : 0.42;

      // --- TOP (ADAXIAL) COLOR: lush vibrant photographic raspberry foliage green ---
      // Base albedo is crisp medium-emerald so per-instance color cleanly spans sunlit lime (#82c43a) -> deep emerald (#1e4d28)!
      const chloro = (fbmCoarse - 0.5) * 20 + (fbmFine - 0.5) * 10;
      const ridgeLift = (ridgeProfile - 0.45) * 18 * bladeMask;
      const tipFresh = smoothstep(clamp((v - 0.55) / 0.42, 0, 1)) * 0.24;

      let tr = 52 + ridgeLift * 0.8 + tipFresh * 22 + chloro * 0.6;
      let tg = 112 + ridgeLift * 1.15 + tipFresh * 26 + chloro * 0.9;
      let tb = 36 + ridgeLift * 0.4 + tipFresh * 6 + chloro * 0.35;

      // Deep sunken lateral vein shadow creases + bright pale chartreuse-green central midrib
      const creaseAO = clamp(1.0 - lateralVein * 0.24 - tertiaryVein * 0.12, 0.72, 1.0);
      tr *= creaseAO;
      tg *= creaseAO;
      tb *= creaseAO;

      // Pale translucent yellow-green midrib & fine central lateral spine
      const brightSpine = midribSmooth * 0.82 + Math.pow(lateralVein, 2.2) * 0.32;
      tr = lerp(tr, 134, brightSpine);
      tg = lerp(tg, 174, brightSpine);
      tb = lerp(tb, 66, brightSpine);

      // Subtle organic speckles
      for (let s = 0; s < microSpots.length; s++) {
        const sp = microSpots[s];
        const d2 = (u - sp.u) * (u - sp.u) + (v - sp.v) * (v - sp.v);
        if (d2 < sp.r * sp.r) {
          const sf = 1 - Math.sqrt(d2) / sp.r;
          if (sp.dark) {
            tr = lerp(tr, 80, sf * 0.36);
            tg = lerp(tg, 74, sf * 0.36);
            tb = lerp(tb, 38, sf * 0.36);
          } else {
            tr = lerp(tr, 128, sf * 0.32);
            tg = lerp(tg, 166, sf * 0.32);
            tb = lerp(tb, 68, sf * 0.32);
          }
        }
      }

      if (v < 0.085 && absDu <= petioleW * 1.15) {
        tr = lerp(tr, 118, 0.75);
        tg = lerp(tg, 148, 0.75);
        tb = lerp(tb, 70, 0.75);
      }

      topImg.data[p4] = clamp(Math.round(tr), 0, 255);
      topImg.data[p4 + 1] = clamp(Math.round(tg), 0, 255);
      topImg.data[p4 + 2] = clamp(Math.round(tb), 0, 255);
      topImg.data[p4 + 3] = 255;

      // --- UNDERSIDE (ABAXIAL) COLOR: authentic dusty matte sage-silver (#82997a), NEVER chalky white ---
      const fuzzNoise = tileFbm(u, v, 32, 32, 3, 1451);
      let ur = 122 + (fuzzNoise - 0.5) * 16 + (fbmCoarse - 0.5) * 12;
      let ug = 148 + (fuzzNoise - 0.5) * 16 + (fbmCoarse - 0.5) * 12;
      let ub = 114 + (fuzzNoise - 0.5) * 14 + (fbmCoarse - 0.5) * 10;
      // Crisp darker-olive raised venation on underside
      ur = lerp(ur, 88, midribSmooth * 0.72 + lateralVein * 0.54 + tertiaryVein * 0.24);
      ug = lerp(ug, 116, midribSmooth * 0.72 + lateralVein * 0.54 + tertiaryVein * 0.24);
      ub = lerp(ub, 70, midribSmooth * 0.72 + lateralVein * 0.54 + tertiaryVein * 0.24);

      underImg.data[p4] = clamp(Math.round(ur), 0, 255);
      underImg.data[p4 + 1] = clamp(Math.round(ug), 0, 255);
      underImg.data[p4 + 2] = clamp(Math.round(ub), 0, 255);
      underImg.data[p4 + 3] = 255;

      // --- ALPHA CUTOUT ---
      const aByte = Math.round(alpha * 255);
      alphaImg.data[p4] = aByte;
      alphaImg.data[p4 + 1] = aByte;
      alphaImg.data[p4 + 2] = aByte;
      alphaImg.data[p4 + 3] = 255;

      // --- VELVETY MATTE BOTANICAL ROUGHNESS (0.76-0.92, zero waxed/plastic specular glare!) ---
      const roughVal = clamp(
        0.78 + totalVein * 0.10 + (1 - ridgeProfile) * 0.05 + (fbmFine - 0.5) * 0.06,
        0.72,
        0.94,
      );
      const rByte = Math.round(roughVal * 255);
      roughImg.data[p4] = rByte;
      roughImg.data[p4 + 1] = rByte;
      roughImg.data[p4 + 2] = rByte;
      roughImg.data[p4 + 3] = 255;
    }
  }

  topCtx.putImageData(topImg, 0, 0);
  underCtx.putImageData(underImg, 0, 0);
  alphaCtx.putImageData(alphaImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);

  const leafTopMap = new THREE.CanvasTexture(topCanvas);
  leafTopMap.colorSpace = THREE.SRGBColorSpace;
  leafTopMap.anisotropy = 4;

  const leafUndersideMap = new THREE.CanvasTexture(underCanvas);
  leafUndersideMap.colorSpace = THREE.SRGBColorSpace;
  leafUndersideMap.anisotropy = 4;

  const leafAlphaMap = new THREE.CanvasTexture(alphaCanvas);
  leafAlphaMap.colorSpace = THREE.NoColorSpace;
  leafAlphaMap.anisotropy = 4;

  const leafRoughnessMap = new THREE.CanvasTexture(roughCanvas);
  leafRoughnessMap.colorSpace = THREE.NoColorSpace;
  leafRoughnessMap.anisotropy = 4;

  // Natural velvety herringbone vein relief (crisp photography without hard plastic edges)
  const leafNormalMap = heightFieldToNormalTexture(heights, size, size, 3.6, false);

  return { leafTopMap, leafUndersideMap, leafAlphaMap, leafNormalMap, leafRoughnessMap };
}

/**
 * Generates seamless fuzzy herbaceous/woody raspberry stem bark PBR textures.
 * Neutral bright parchment base multiplies cleanly with per-vertex colors:
 * woody tan-brown near soil -> fresh fuzzy sage-green & lime-green upper fruiting stems!
 */
function buildCaneBarkTextures(size = 512): {
  caneBarkMap: THREE.CanvasTexture;
  caneBarkNormalMap: THREE.CanvasTexture;
  caneBarkRoughnessMap: THREE.CanvasTexture;
} {
  const diffCanvas = createCanvas(size, size);
  const roughCanvas = createCanvas(size, size);
  const diffCtx = diffCanvas.getContext('2d')!;
  const roughCtx = roughCanvas.getContext('2d')!;

  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);

  const rng = createRng(99317);
  const lenticels: Array<{ u: number; v: number; rx: number; ry: number }> = [];
  for (let i = 0; i < 48; i++) {
    lenticels.push({
      u: rng(),
      v: rng(),
      rx: 0.011 + rng() * 0.018,
      ry: 0.0025 + rng() * 0.004,
    });
  }

  for (let py = 0; py < size; py++) {
    const v = py / size;
    for (let px = 0; px < size; px++) {
      const u = px / size;

      const fibers = tileFbm(u, v, 22, 4, 4, 111);
      const fineFuzz = tileFbm(u, v, 56, 14, 3, 223);
      const peelWave = tileFbm(u, v, 10, 3, 3, 449);
      const peelEdge = Math.abs(Math.sin((u * 8.0 + peelWave * 2.0) * Math.PI));
      const peelFlake = smoothstep(clamp((peelEdge - 0.76) / 0.22, 0, 1));
      const peelCrevice = smoothstep(clamp((0.14 - peelEdge) / 0.14, 0, 1));

      let lenticelFactor = 0;
      for (let i = 0; i < lenticels.length; i++) {
        const l = lenticels[i];
        let du = Math.abs(u - l.u);
        if (du > 0.5) du = 1 - du;
        let dv = Math.abs(v - l.v);
        if (dv > 0.5) dv = 1 - dv;
        const d = (du / l.rx) ** 2 + (dv / l.ry) ** 2;
        if (d < 1.0) lenticelFactor = Math.max(lenticelFactor, 1 - d);
      }

      const h = clamp(
        0.5 +
          (fibers - 0.5) * 0.28 +
          (fineFuzz - 0.5) * 0.18 +
          peelFlake * 0.14 -
          peelCrevice * 0.18 +
          lenticelFactor * 0.12,
        0,
        1,
      );
      heights[py * size + px] = h;

      const shade =
        0.84 +
        (fibers - 0.5) * 0.22 +
        (fineFuzz - 0.5) * 0.12 -
        peelCrevice * 0.14 +
        peelFlake * 0.09;
      let r = 232 * shade;
      let g = 236 * shade;
      let b = 224 * shade;

      if (lenticelFactor > 0.05) {
        r = lerp(r, 244, lenticelFactor * 0.5);
        g = lerp(g, 238, lenticelFactor * 0.5);
        b = lerp(b, 212, lenticelFactor * 0.5);
      }

      const p4 = (py * size + px) * 4;
      diffImg.data[p4] = clamp(Math.round(r), 0, 255);
      diffImg.data[p4 + 1] = clamp(Math.round(g), 0, 255);
      diffImg.data[p4 + 2] = clamp(Math.round(b), 0, 255);
      diffImg.data[p4 + 3] = 255;

      // Soft fuzzy herbaceous matte roughness (~0.74 - 0.92)
      const rough = clamp(0.80 + peelFlake * 0.10 + (fineFuzz - 0.5) * 0.14, 0.64, 0.96);
      const rByte = Math.round(rough * 255);
      roughImg.data[p4] = rByte;
      roughImg.data[p4 + 1] = rByte;
      roughImg.data[p4 + 2] = rByte;
      roughImg.data[p4 + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);

  const caneBarkMap = new THREE.CanvasTexture(diffCanvas);
  caneBarkMap.colorSpace = THREE.SRGBColorSpace;
  caneBarkMap.wrapS = THREE.RepeatWrapping;
  caneBarkMap.wrapT = THREE.RepeatWrapping;
  caneBarkMap.anisotropy = 4;

  const caneBarkRoughnessMap = new THREE.CanvasTexture(roughCanvas);
  caneBarkRoughnessMap.colorSpace = THREE.NoColorSpace;
  caneBarkRoughnessMap.wrapS = THREE.RepeatWrapping;
  caneBarkRoughnessMap.wrapT = THREE.RepeatWrapping;
  caneBarkRoughnessMap.anisotropy = 4;

  const caneBarkNormalMap = heightFieldToNormalTexture(heights, size, size, 2.3, true);

  return { caneBarkMap, caneBarkNormalMap, caneBarkRoughnessMap };
}

/**
 * Generates seamless velvety matte-juicy drupelet berry skin textures:
 * - Soft taut cellular dimple micro-bump
 * - Fine velvety peach-fuzz micro-roughness (matte velvet ~0.44-0.66, NOT shiny plastic!)
 */
function buildDrupeletTextures(size = 256): {
  drupeletMap: THREE.CanvasTexture;
  drupeletNormalMap: THREE.CanvasTexture;
  drupeletRoughnessMap: THREE.CanvasTexture;
} {
  const diffCanvas = createCanvas(size, size);
  const roughCanvas = createCanvas(size, size);
  const diffCtx = diffCanvas.getContext('2d')!;
  const roughCtx = roughCanvas.getContext('2d')!;

  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);

  for (let py = 0; py < size; py++) {
    const v = py / size;
    for (let px = 0; px < size; px++) {
      const u = px / size;

      const cellNoise = tileFbm(u, v, 12, 12, 4, 515);
      const pubescence = tileFbm(u, v, 36, 36, 3, 818);
      const hairTip = smoothstep(clamp((pubescence - 0.62) / 0.26, 0, 1));

      const h = clamp(0.5 + (cellNoise - 0.5) * 0.24 + hairTip * 0.20, 0, 1);
      heights[py * size + px] = h;

      // Pure warm-bright neutral albedo so ripeness material color stays maximally vivid!
      const lum = 0.94 + (cellNoise - 0.5) * 0.1 + hairTip * 0.05;
      const r = clamp(Math.round(255 * lum), 0, 255);
      const g = clamp(Math.round(250 * lum), 0, 255);
      const b = clamp(Math.round(248 * lum), 0, 255);

      const p4 = (py * size + px) * 4;
      diffImg.data[p4] = r;
      diffImg.data[p4 + 1] = g;
      diffImg.data[p4 + 2] = b;
      diffImg.data[p4 + 3] = 255;

      // Velvety matte raspberry drupelet skin (~0.56 base with ~0.82 soft peach-fuzz speckles, zero plastic glare!)
      const rough = clamp(0.56 + (cellNoise - 0.5) * 0.1 + hairTip * 0.26, 0.46, 0.88);
      const rByte = Math.round(rough * 255);
      roughImg.data[p4] = rByte;
      roughImg.data[p4 + 1] = rByte;
      roughImg.data[p4 + 2] = rByte;
      roughImg.data[p4 + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);

  const drupeletMap = new THREE.CanvasTexture(diffCanvas);
  drupeletMap.colorSpace = THREE.SRGBColorSpace;
  drupeletMap.wrapS = THREE.RepeatWrapping;
  drupeletMap.wrapT = THREE.RepeatWrapping;

  const drupeletRoughnessMap = new THREE.CanvasTexture(roughCanvas);
  drupeletRoughnessMap.colorSpace = THREE.NoColorSpace;
  drupeletRoughnessMap.wrapS = THREE.RepeatWrapping;
  drupeletRoughnessMap.wrapT = THREE.RepeatWrapping;

  const drupeletNormalMap = heightFieldToNormalTexture(heights, size, size, 1.35, true);

  return { drupeletMap, drupeletNormalMap, drupeletRoughnessMap };
}

/**
 * Generates creamy-white pithy conical receptacle (torus) PBR textures
 * with tiny recessed drupelet attachment sockets.
 */
function buildReceptacleTextures(size = 256): {
  receptacleMap: THREE.CanvasTexture;
  receptacleNormalMap: THREE.CanvasTexture;
  receptacleRoughnessMap: THREE.CanvasTexture;
} {
  const diffCanvas = createCanvas(size, size);
  const roughCanvas = createCanvas(size, size);
  const diffCtx = diffCanvas.getContext('2d')!;
  const roughCtx = roughCanvas.getContext('2d')!;

  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);

  for (let py = 0; py < size; py++) {
    const v = 1.0 - py / size;
    for (let px = 0; px < size; px++) {
      const u = px / size;

      const pithNoise = tileFbm(u, v, 12, 12, 3, 627);
      const rows = 10.0;
      const cols = 11.0;
      const rowIdx = Math.floor(v * rows);
      const su = ((u * cols + (rowIdx % 2) * 0.5) % 1.0) - 0.5;
      const sv = ((v * rows) % 1.0) - 0.5;
      const pitDist = Math.sqrt(su * su + sv * sv);
      const pit = smoothstep(clamp((0.36 - pitDist) / 0.32, 0, 1));

      const h = clamp(0.62 - pit * 0.36 + (pithNoise - 0.5) * 0.14, 0, 1);
      heights[py * size + px] = h;

      const baseGreen = smoothstep(clamp((0.24 - v) / 0.24, 0, 1));
      const shade = 0.94 + (pithNoise - 0.5) * 0.08 - pit * 0.11;
      const r = lerp(248, 206, baseGreen) * shade;
      const g = lerp(241, 218, baseGreen) * shade;
      const b = lerp(218, 168, baseGreen) * shade;

      const p4 = (py * size + px) * 4;
      diffImg.data[p4] = clamp(Math.round(r), 0, 255);
      diffImg.data[p4 + 1] = clamp(Math.round(g), 0, 255);
      diffImg.data[p4 + 2] = clamp(Math.round(b), 0, 255);
      diffImg.data[p4 + 3] = 255;

      const rough = clamp(0.56 - pit * 0.14 + (pithNoise - 0.5) * 0.1, 0.34, 0.78);
      const rByte = Math.round(rough * 255);
      roughImg.data[p4] = rByte;
      roughImg.data[p4 + 1] = rByte;
      roughImg.data[p4 + 2] = rByte;
      roughImg.data[p4 + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);

  const receptacleMap = new THREE.CanvasTexture(diffCanvas);
  receptacleMap.colorSpace = THREE.SRGBColorSpace;
  receptacleMap.wrapS = THREE.RepeatWrapping;
  receptacleMap.wrapT = THREE.ClampToEdgeWrapping;

  const receptacleRoughnessMap = new THREE.CanvasTexture(roughCanvas);
  receptacleRoughnessMap.colorSpace = THREE.NoColorSpace;
  receptacleRoughnessMap.wrapS = THREE.RepeatWrapping;
  receptacleRoughnessMap.wrapT = THREE.ClampToEdgeWrapping;

  const receptacleNormalMap = heightFieldToNormalTexture(heights, size, size, 2.3, true);

  return { receptacleMap, receptacleNormalMap, receptacleRoughnessMap };
}

/**
 * Generates fresh fuzzy light-sage green sepal textures for starry 5-pointed raspberry calyxes.
 */
function buildCalyxTextures(size = 256): {
  calyxMap: THREE.CanvasTexture;
  calyxNormalMap: THREE.CanvasTexture;
} {
  const diffCanvas = createCanvas(size, size);
  const diffCtx = diffCanvas.getContext('2d')!;
  const diffImg = diffCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);

  for (let py = 0; py < size; py++) {
    const v = 1.0 - py / size;
    for (let px = 0; px < size; px++) {
      const u = px / size;
      const striations = tileFbm(u, v, 18, 4, 3, 731);
      const fuzz = tileFbm(u, v, 36, 36, 2, 919);

      heights[py * size + px] = clamp(0.5 + (striations - 0.5) * 0.28 + (fuzz - 0.5) * 0.16, 0, 1);

      const edgeFuzz = smoothstep(clamp((Math.abs(u - 0.5) - 0.3) / 0.2, 0, 1));
      let r = 104 + (striations - 0.5) * 18 + edgeFuzz * 28;
      let g = 144 + (striations - 0.5) * 22 + edgeFuzz * 24;
      let b = 72 + (striations - 0.5) * 14 + edgeFuzz * 24;

      // Delicate pale-olive acuminate sepal tip
      const tipTone = smoothstep(clamp((v - 0.8) / 0.2, 0, 1));
      r = lerp(r, 148, tipTone * 0.4);
      g = lerp(g, 162, tipTone * 0.4);
      b = lerp(b, 102, tipTone * 0.4);

      const p4 = (py * size + px) * 4;
      diffImg.data[p4] = clamp(Math.round(r), 0, 255);
      diffImg.data[p4 + 1] = clamp(Math.round(g), 0, 255);
      diffImg.data[p4 + 2] = clamp(Math.round(b), 0, 255);
      diffImg.data[p4 + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  const calyxMap = new THREE.CanvasTexture(diffCanvas);
  calyxMap.colorSpace = THREE.SRGBColorSpace;
  calyxMap.wrapS = THREE.ClampToEdgeWrapping;
  calyxMap.wrapT = THREE.ClampToEdgeWrapping;

  const calyxNormalMap = heightFieldToNormalTexture(heights, size, size, 1.8, false);
  return { calyxMap, calyxNormalMap };
}

let cachedTextures: PlantTextureSet | null = null;

/**
 * Returns (and caches) the complete 1024px/512px procedural botanical PBR texture set.
 */
export function getPlantTextures(): PlantTextureSet {
  if (cachedTextures) return cachedTextures;

  const leaf = buildRaspberryLeafTextures(1024);
  const bark = buildCaneBarkTextures(512);
  const drupelet = buildDrupeletTextures(256);
  const receptacle = buildReceptacleTextures(256);
  const calyx = buildCalyxTextures(256);

  const set: PlantTextureSet = {
    ...leaf,
    ...bark,
    ...drupelet,
    ...receptacle,
    ...calyx,
    dispose() {
      this.leafTopMap.dispose();
      this.leafUndersideMap.dispose();
      this.leafAlphaMap.dispose();
      this.leafNormalMap.dispose();
      this.leafRoughnessMap.dispose();
      this.caneBarkMap.dispose();
      this.caneBarkNormalMap.dispose();
      this.caneBarkRoughnessMap.dispose();
      this.drupeletMap.dispose();
      this.drupeletNormalMap.dispose();
      this.drupeletRoughnessMap.dispose();
      this.receptacleMap.dispose();
      this.receptacleNormalMap.dispose();
      this.receptacleRoughnessMap.dispose();
      this.calyxMap.dispose();
      this.calyxNormalMap.dispose();
      if (cachedTextures === this) {
        cachedTextures = null;
      }
    },
  };

  cachedTextures = set;
  return set;
}
