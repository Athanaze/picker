import * as THREE from 'three';

export interface PBRTextureSet {
  map: THREE.CanvasTexture;
  normalMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
  aoMap?: THREE.CanvasTexture;
}

export interface EnvironmentTextureBundle {
  soil: PBRTextureSet;
  mulch: PBRTextureSet;
  laneTrack: PBRTextureSet;
  fieldGrass: PBRTextureSet;
  trellisWood: PBRTextureSet;
  galvanizedWire: PBRTextureSet;
  distantFoliage: PBRTextureSet;
  flankingLeafSprayMap: THREE.CanvasTexture;
  flankingLeafSprayNormal: THREE.CanvasTexture;
  treeCanopyCardMap: THREE.CanvasTexture;
  treeCanopyCardNormal: THREE.CanvasTexture;
  weedTuftMap: THREE.CanvasTexture;
  dispose: () => void;
}

/** Deterministic Mulberry32 PRNG */
function createRng(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash2D(ix: number, iy: number, seed: number): number {
  let h = Math.imul(ix, 374761393) + Math.imul(iy, 668265263) + Math.imul(seed, 1442695041);
  h = (h ^ (h >>> 13)) >>> 0;
  h = Math.imul(h, 1274126177) >>> 0;
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

function fade(t: number): number {
  return t * t * t * (t * (t * 6 - 15) + 10);
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

function clamp(v: number, min: number, max: number): number {
  return v < min ? min : v > max ? max : v;
}

/** Periodic seamless 2D value noise over [0, periodX) x [0, periodY) */
function periodicValueNoise(
  x: number,
  y: number,
  periodX: number,
  periodY: number,
  seed: number,
): number {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = fade(x - xi);
  const yf = fade(y - yi);

  const x0 = ((xi % periodX) + periodX) % periodX;
  const x1 = (x0 + 1) % periodX;
  const y0 = ((yi % periodY) + periodY) % periodY;
  const y1 = (y0 + 1) % periodY;

  const v00 = hash2D(x0, y0, seed);
  const v10 = hash2D(x1, y0, seed);
  const v01 = hash2D(x0, y1, seed);
  const v11 = hash2D(x1, y1, seed);

  return lerp(lerp(v00, v10, xf), lerp(v01, v11, xf), yf);
}

/** Seamless tileable multi-octave fBm in normalized UV [0, 1] */
function periodicFbm(
  u: number,
  v: number,
  baseFreqX: number,
  baseFreqY: number,
  octaves: number,
  seed: number,
  persistence = 0.5,
): number {
  let sum = 0;
  let amp = 0.5;
  let norm = 0;
  let fx = baseFreqX;
  let fy = baseFreqY;

  for (let o = 0; o < octaves; o++) {
    sum += amp * periodicValueNoise(u * fx, v * fy, fx, fy, seed + o * 97);
    norm += amp;
    amp *= persistence;
    fx *= 2;
    fy *= 2;
  }
  return sum / norm;
}

/** Periodic seamless 2D Voronoi returning { f1, f2, cellId } */
function periodicVoronoi(
  u: number,
  v: number,
  cellsX: number,
  cellsY: number,
  seed: number,
): { f1: number; f2: number; cellId: number } {
  const gx = u * cellsX;
  const gy = v * cellsY;
  const ix = Math.floor(gx);
  const iy = Math.floor(gy);

  let f1 = 1e9;
  let f2 = 1e9;
  let cellId = 0;

  for (let dy = -1; dy <= 1; dy++) {
    for (let dx = -1; dx <= 1; dx++) {
      const cx = (((ix + dx) % cellsX) + cellsX) % cellsX;
      const cy = (((iy + dy) % cellsY) + cellsY) % cellsY;
      const px = ix + dx + hash2D(cx, cy, seed + 13);
      const py = iy + dy + hash2D(cx, cy, seed + 37);
      const ddx = gx - px;
      const ddy = gy - py;
      const dist = Math.sqrt(ddx * ddx + ddy * ddy);
      if (dist < f1) {
        f2 = f1;
        f1 = dist;
        cellId = hash2D(cx, cy, seed + 71);
      } else if (dist < f2) {
        f2 = dist;
      }
    }
  }
  return { f1, f2, cellId };
}

function makeCanvas(size: number): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = size;
  c.height = size;
  return c;
}

function configureTexture(
  canvas: HTMLCanvasElement,
  isColor: boolean,
  repeatX = 1,
  repeatY = 1,
  wrapS: THREE.Wrapping = THREE.RepeatWrapping,
  wrapT: THREE.Wrapping = THREE.RepeatWrapping,
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = wrapS;
  tex.wrapT = wrapT;
  tex.repeat.set(repeatX, repeatY);
  tex.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.anisotropy = 8;
  tex.generateMipmaps = true;
  tex.needsUpdate = true;
  return tex;
}

/** Synthesize seamless tangent-space OpenGL normal map from float height buffer [0..1] */
function heightToNormalCanvas(height: Float32Array, size: number, strength: number): HTMLCanvasElement {
  const canvas = makeCanvas(size);
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;
  const mask = size - 1;

  for (let y = 0; y < size; y++) {
    const yUp = (y - 1) & mask;
    const yDown = (y + 1) & mask;
    for (let x = 0; x < size; x++) {
      const xLeft = (x - 1) & mask;
      const xRight = (x + 1) & mask;

      // Sobel kernel for clean anti-aliased normals
      const tl = height[yUp * size + xLeft];
      const tc = height[yUp * size + x];
      const tr = height[yUp * size + xRight];
      const ml = height[y * size + xLeft];
      const mr = height[y * size + xRight];
      const bl = height[yDown * size + xLeft];
      const bc = height[yDown * size + x];
      const br = height[yDown * size + xRight];

      const dX = (tr + 2 * mr + br) - (tl + 2 * ml + bl);
      // Canvas Y increases downward while UV V increases upward
      const dY = (bl + 2 * bc + br) - (tl + 2 * tc + tr);

      let nx = -dX * strength;
      let ny = dY * strength;
      let nz = 1.0;
      const invLen = 1.0 / Math.sqrt(nx * nx + ny * ny + nz * nz);
      nx *= invLen;
      ny *= invLen;
      nz *= invLen;

      const idx = (y * size + x) * 4;
      data[idx] = Math.round((nx * 0.5 + 0.5) * 255);
      data[idx + 1] = Math.round((ny * 0.5 + 0.5) * 255);
      data[idx + 2] = Math.round((nz * 0.5 + 0.5) * 255);
      data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

function grayscaleToCanvas(values: Float32Array, size: number): HTMLCanvasElement {
  const canvas = makeCanvas(size);
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;
  for (let i = 0; i < size * size; i++) {
    const v = Math.round(clamp(values[i], 0, 1) * 255);
    const idx = i * 4;
    data[idx] = v;
    data[idx + 1] = v;
    data[idx + 2] = v;
    data[idx + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

/** 1. Furrowed rich dark loamy farm soil with clods, moisture variation, and fine pebbles */
function generateSoilTextures(): PBRTextureSet {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const ctx = colorCanvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;

  const height = new Float32Array(size * size);
  const rough = new Float32Array(size * size);
  const ao = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const i = y * size + x;

      // Gentle agricultural tillage furrows running along V
      const warp = periodicFbm(u, v, 4, 4, 3, 101) * 0.14;
      const furrow = 0.5 + 0.5 * Math.sin((u + warp) * Math.PI * 2 * 5);

      // Multi-scale soil clods
      const clodBig = periodicVoronoi(u, v, 10, 10, 211);
      const clodMed = periodicVoronoi(u, v, 24, 24, 307);
      const clodProfile = clamp(1.0 - clodBig.f1 * 1.15, 0, 1) * 0.55 +
        clamp(1.0 - clodMed.f1 * 1.25, 0, 1) * 0.45;

      const fineGrit = periodicFbm(u, v, 16, 16, 4, 409, 0.56);
      const moisture = periodicFbm(u, v, 3, 3, 3, 521);

      // Tiny pale mineral pebbles embedded in soil
      const pebbleVor = periodicVoronoi(u, v, 38, 38, 617);
      const isPebble = pebbleVor.cellId > 0.87 && pebbleVor.f1 < 0.23;
      const pebbleFactor = isPebble ? clamp((0.23 - pebbleVor.f1) / 0.12, 0, 1) : 0;

      const h = clamp(
        furrow * 0.34 + clodProfile * 0.36 + fineGrit * 0.24 + pebbleFactor * 0.22,
        0,
        1,
      );
      height[i] = h;

      // Dark rich loamy brown palette with damp valleys and warmer dry clod tops
      const dampness = clamp((1 - furrow) * 0.45 + moisture * 0.55, 0, 1);
      const darkFactor = lerp(1.06, 0.66, dampness);

      let r = lerp(42, 86, h) * darkFactor + (clodBig.cellId - 0.5) * 10;
      let g = lerp(29, 62, h) * darkFactor + (clodMed.cellId - 0.5) * 7;
      let b = lerp(19, 41, h) * darkFactor;

      // Subtle organic humus bits
      if (fineGrit > 0.72 && !isPebble) {
        const humus = (fineGrit - 0.72) * 1.6;
        r = lerp(r, 108, humus * 0.35);
        g = lerp(g, 82, humus * 0.35);
        b = lerp(b, 52, humus * 0.35);
      }

      // Quartz / limestone grit pebbles
      if (pebbleFactor > 0) {
        const tone = 118 + pebbleVor.cellId * 55;
        r = lerp(r, tone + 8, pebbleFactor * 0.85);
        g = lerp(g, tone + 2, pebbleFactor * 0.85);
        b = lerp(b, tone - 8, pebbleFactor * 0.85);
      }

      const idx = i * 4;
      data[idx] = clamp(Math.round(r), 0, 255);
      data[idx + 1] = clamp(Math.round(g), 0, 255);
      data[idx + 2] = clamp(Math.round(b), 0, 255);
      data[idx + 3] = 255;

      rough[i] = clamp(lerp(0.95, 0.72, dampness) - pebbleFactor * 0.15, 0.55, 0.98);
      ao[i] = clamp(0.48 + h * 0.52, 0.42, 1.0);
    }
  }
  ctx.putImageData(img, 0, 0);

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 3.2), false),
    roughnessMap: configureTexture(grayscaleToCanvas(rough, size), false),
    aoMap: configureTexture(grayscaleToCanvas(ao, size), false),
  };
}

/** Helper to draw a shape seamlessly wrapped across all 9 periodic tile offsets */
function drawWrapped(
  ctx: CanvasRenderingContext2D,
  size: number,
  x: number,
  y: number,
  margin: number,
  drawFn: (ox: number, oy: number) => void,
): void {
  const minDx = x < margin ? 1 : 0;
  const maxDx = x > size - margin ? -1 : 0;
  const minDy = y < margin ? 1 : 0;
  const maxDy = y > size - margin ? -1 : 0;

  const dxs = [0];
  if (minDx !== 0) dxs.push(1);
  if (maxDx !== 0) dxs.push(-1);

  const dys = [0];
  if (minDy !== 0) dys.push(1);
  if (maxDy !== 0) dys.push(-1);

  for (const dx of dxs) {
    for (const dy of dys) {
      drawFn(x + dx * size, y + dy * size);
    }
  }
}

/** 2. Golden-tan layered straw & cedar wood-chip mulch over dark soil */
function generateMulchTextures(): PBRTextureSet {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const cCtx = colorCanvas.getContext('2d')!;
  const heightCanvas = makeCanvas(size);
  const hCtx = heightCanvas.getContext('2d')!;
  const roughCanvas = makeCanvas(size);
  const rCtx = roughCanvas.getContext('2d')!;

  const rng = createRng(19847);

  // Dark rich soil underlayer
  cCtx.fillStyle = '#2d2015';
  cCtx.fillRect(0, 0, size, size);
  hCtx.fillStyle = 'rgb(28,28,28)';
  hCtx.fillRect(0, 0, size, size);
  rCtx.fillStyle = 'rgb(238,238,238)';
  rCtx.fillRect(0, 0, size, size);

  // Subtle organic dark earth speckles under mulch
  for (let i = 0; i < 650; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const rad = 2 + rng() * 7;
    const shade = Math.floor(28 + rng() * 26);
    drawWrapped(cCtx, size, x, y, 12, (ox, oy) => {
      cCtx.fillStyle = `rgb(${shade + 14},${shade + 4},${Math.max(10, shade - 6)})`;
      cCtx.beginPath();
      cCtx.arc(ox, oy, rad, 0, Math.PI * 2);
      cCtx.fill();
    });
  }

  // Layer 1: Dark weathered cedar wood chips & shredded bark (680 pieces)
  const chipPalette = [
    [118, 84, 51],
    [138, 102, 62],
    [95, 68, 41],
    [152, 115, 72],
    [79, 56, 35],
    [129, 97, 64],
  ];

  for (let i = 0; i < 680; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const angle = rng() * Math.PI * 2;
    const len = 10 + rng() * 24;
    const wid = 3.5 + rng() * 8.5;
    const col = chipPalette[Math.floor(rng() * chipPalette.length)];
    const lum = 0.8 + rng() * 0.35;
    const r = clamp(Math.round(col[0] * lum), 0, 255);
    const g = clamp(Math.round(col[1] * lum), 0, 255);
    const b = clamp(Math.round(col[2] * lum), 0, 255);
    const hVal = Math.round(70 + (i / 680) * 115);
    const rVal = Math.round(188 + rng() * 48);

    // Slight chip irregularity
    const j1 = (rng() - 0.5) * 0.3;
    const j2 = (rng() - 0.5) * 0.3;

    const drawChip = (ctx: CanvasRenderingContext2D, ox: number, oy: number, fill: string, shadow: boolean) => {
      ctx.save();
      ctx.translate(ox, oy);
      ctx.rotate(angle);
      if (shadow) {
        ctx.fillStyle = 'rgba(18, 12, 7, 0.42)';
        ctx.fillRect(-len * 0.5 + 1.5, -wid * 0.5 + 2.0, len, wid);
      }
      ctx.fillStyle = fill;
      ctx.beginPath();
      ctx.moveTo(-len * 0.5, -wid * (0.42 + j1));
      ctx.lineTo(len * 0.46, -wid * (0.48 - j2));
      ctx.lineTo(len * 0.52, wid * (0.42 + j2));
      ctx.lineTo(-len * 0.45, wid * (0.46 - j1));
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    };

    drawWrapped(cCtx, size, x, y, 28, (ox, oy) => {
      drawChip(cCtx, ox, oy, `rgb(${r},${g},${b})`, true);
      // Subtle wood-grain fiber streak on chip
      cCtx.save();
      cCtx.translate(ox, oy);
      cCtx.rotate(angle);
      cCtx.strokeStyle = `rgba(${Math.max(0, r - 35)},${Math.max(0, g - 28)},${Math.max(0, b - 20)},0.45)`;
      cCtx.lineWidth = 1;
      cCtx.beginPath();
      cCtx.moveTo(-len * 0.42, 0);
      cCtx.lineTo(len * 0.42, 0);
      cCtx.stroke();
      cCtx.restore();
    });
    drawWrapped(hCtx, size, x, y, 28, (ox, oy) => {
      drawChip(hCtx, ox, oy, `rgb(${hVal},${hVal},${hVal})`, false);
    });
    drawWrapped(rCtx, size, x, y, 28, (ox, oy) => {
      drawChip(rCtx, ox, oy, `rgb(${rVal},${rVal},${rVal})`, false);
    });
  }

  // Layer 2: Golden-tan organic straw stalks interwoven on top (820 stems)
  const strawPalette = [
    [194, 158, 94],
    [176, 138, 76],
    [208, 176, 112],
    [158, 124, 68],
    [186, 152, 92],
  ];

  for (let i = 0; i < 820; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const angle = rng() * Math.PI * 2;
    const len = 16 + rng() * 38;
    const wid = 1.4 + rng() * 2.4;
    const bend = (rng() - 0.5) * 6;
    const col = strawPalette[Math.floor(rng() * strawPalette.length)];
    const lum = 0.85 + rng() * 0.25;
    const r = clamp(Math.round(col[0] * lum), 0, 255);
    const g = clamp(Math.round(col[1] * lum), 0, 255);
    const b = clamp(Math.round(col[2] * lum), 0, 255);
    const hVal = Math.round(145 + (i / 820) * 105);
    const rVal = Math.round(168 + rng() * 44);

    const drawStraw = (ctx: CanvasRenderingContext2D, ox: number, oy: number, stroke: string, w: number) => {
      ctx.save();
      ctx.translate(ox, oy);
      ctx.rotate(angle);
      ctx.strokeStyle = stroke;
      ctx.lineWidth = w;
      ctx.lineCap = 'round';
      ctx.beginPath();
      ctx.moveTo(-len * 0.5, 0);
      ctx.quadraticCurveTo(0, bend, len * 0.5, 0);
      ctx.stroke();
      ctx.restore();
    };

    drawWrapped(cCtx, size, x, y, 42, (ox, oy) => {
      drawStraw(cCtx, ox + 1.2, oy + 1.6, 'rgba(20, 13, 6, 0.36)', wid + 0.8);
      drawStraw(cCtx, ox, oy, `rgb(${r},${g},${b})`, wid);
      // Bright sun-caught central ridge along straw stem
      drawStraw(
        cCtx,
        ox,
        oy,
        `rgba(${Math.min(255, r + 32)},${Math.min(255, g + 28)},${Math.min(255, b + 20)},0.45)`,
        wid * 0.42,
      );
    });
    drawWrapped(hCtx, size, x, y, 42, (ox, oy) => {
      drawStraw(hCtx, ox, oy, `rgb(${hVal},${hVal},${hVal})`, wid + 0.6);
    });
    drawWrapped(rCtx, size, x, y, 42, (ox, oy) => {
      drawStraw(rCtx, ox, oy, `rgb(${rVal},${rVal},${rVal})`, wid + 0.6);
    });
  }

  // Extract height float buffer from heightCanvas
  const hImg = hCtx.getImageData(0, 0, size, size).data;
  const height = new Float32Array(size * size);
  for (let i = 0; i < size * size; i++) {
    height[i] = hImg[i * 4] / 255;
  }

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 3.0), false),
    roughnessMap: configureTexture(roughCanvas, false),
  };
}

/** 3. Sharp 1024px mowed grass, clover & worn soil wheel-track lane (U = across lane, V = along row) */
function generateLaneTrackTextures(): PBRTextureSet {
  const size = 1024;
  const colorCanvas = makeCanvas(size);
  const ctx = colorCanvas.getContext('2d')!;
  const heightCanvas = makeCanvas(size);
  const hCtx = heightCanvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;

  const baseHeight = new Float32Array(size * size);
  const rough = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const i = y * size + x;

      const patchNoise = periodicFbm(u, v, 5, 7, 4, 701);
      const bladeNoise = periodicFbm(u, v, 32, 32, 3, 733, 0.62);
      const gritNoise = periodicFbm(u, v, 24, 24, 3, 757, 0.58);

      // Twin worn agricultural wheel/foot tracks around u = 0.28 and u = 0.72
      const trackWarp = (patchNoise - 0.5) * 0.065;
      const dLeft = Math.abs(u - (0.28 + trackWarp));
      const dRight = Math.abs(u - (0.72 - trackWarp));
      const trackFactor = Math.max(
        Math.exp(-(dLeft * dLeft) / 0.0072),
        Math.exp(-(dRight * dRight) / 0.0072),
      );

      // Soil/dirt visibility: strongest in tracks, patchy in center, lush grass at shoulders
      const dirtMix = clamp(trackFactor * 0.88 + (patchNoise - 0.48) * 0.64, 0, 1);

      // Fresh sunlit meadow ryegrass + deep turf underlayer
      const grassR = lerp(52, 98, bladeNoise) + (patchNoise - 0.5) * 16;
      const grassG = lerp(78, 134, bladeNoise) + (patchNoise - 0.5) * 20;
      const grassB = lerp(28, 54, bladeNoise);

      // Compacted farm path loam & gravel grit
      const dirtR = lerp(76, 122, gritNoise);
      const dirtG = lerp(58, 92, gritNoise);
      const dirtB = lerp(38, 62, gritNoise);

      const r = lerp(grassR, dirtR, dirtMix);
      const g = lerp(grassG, dirtG, dirtMix);
      const b = lerp(grassB, dirtB, dirtMix);

      const idx = i * 4;
      data[idx] = clamp(Math.round(r), 0, 255);
      data[idx + 1] = clamp(Math.round(g), 0, 255);
      data[idx + 2] = clamp(Math.round(b), 0, 255);
      data[idx + 3] = 255;

      baseHeight[i] = clamp(
        0.44 - trackFactor * 0.20 + (1 - dirtMix) * bladeNoise * 0.28 + dirtMix * gritNoise * 0.24,
        0,
        1,
      );
      const puddlePatch = clamp((0.52 - patchNoise) * 2.4, 0, 1) * trackFactor;
      rough[i] = clamp(
        lerp(0.93, 0.78, dirtMix) - puddlePatch * 0.38 + (1 - dirtMix) * bladeNoise * 0.06,
        0.42,
        0.98,
      );
    }
  }
  ctx.putImageData(img, 0, 0);

  // Seed heightCanvas from baseHeight so crisp painted grass blades & pebbles write directly into normals!
  const hImgInit = hCtx.createImageData(size, size);
  for (let i = 0; i < size * size; i++) {
    const hv = Math.round(baseHeight[i] * 255);
    const idx = i * 4;
    hImgInit.data[idx] = hv;
    hImgInit.data[idx + 1] = hv;
    hImgInit.data[idx + 2] = hv;
    hImgInit.data[idx + 3] = 255;
  }
  hCtx.putImageData(hImgInit, 0, 0);

  const rng = createRng(44123);

  // Paint 1,400 tiny compacted soil clods & mineral grit specks in the twin wheel tracks
  for (let i = 0; i < 1400; i++) {
    const sideTrack = rng() < 0.5 ? 0.28 : 0.72;
    const u = clamp(sideTrack + (rng() - 0.5) * 0.22, 0.02, 0.98);
    const x = u * size;
    const y = rng() * size;
    const rad = 1.2 + rng() * 2.8;
    const isPebble = rng() < 0.28;
    const shade = isPebble ? Math.round(125 + rng() * 55) : Math.round(52 + rng() * 38);
    const fill = isPebble
      ? `rgb(${shade + 8},${shade + 2},${shade - 8})`
      : `rgb(${shade + 18},${shade + 6},${Math.max(12, shade - 8)})`;
    drawWrapped(ctx, size, x, y, 8, (ox, oy) => {
      ctx.fillStyle = fill;
      ctx.beginPath();
      ctx.arc(ox, oy, rad, 0, Math.PI * 2);
      ctx.fill();
    });
    drawWrapped(hCtx, size, x, y, 8, (ox, oy) => {
      hCtx.fillStyle = isPebble ? 'rgb(205,205,205)' : 'rgb(148,148,148)';
      hCtx.beginPath();
      hCtx.arc(ox, oy, rad, 0, Math.PI * 2);
      hCtx.fill();
    });
  }

  // Paint 6,200 crisp individual mowed grass blades & dry straw wisps across grassy lane zones
  const bladeColors = [
    [48, 82, 26],
    [62, 102, 32],
    [78, 122, 38],
    [98, 140, 46],
    [38, 66, 22],
    [114, 152, 54],
  ];
  for (let i = 0; i < 6200; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const u = x / size;
    const dTrack = Math.min(Math.abs(u - 0.28), Math.abs(u - 0.72));
    // Sparse grass inside worn tracks, dense crisp turf along center strip & shoulders
    if (dTrack < 0.08 && rng() < 0.78) continue;

    const angle = rng() * Math.PI * 2;
    const len = 7 + rng() * 16;
    const wid = 1.1 + rng() * 1.4;
    const bend = (rng() - 0.5) * 4.5;
    const isDryStraw = rng() < 0.14;
    const col = bladeColors[Math.floor(rng() * bladeColors.length)];
    const strokeCol = isDryStraw
      ? `rgba(${Math.round(176 + rng() * 35)},${Math.round(148 + rng() * 28)},${Math.round(86 + rng() * 22)},0.72)`
      : `rgba(${col[0]},${col[1]},${col[2]},0.84)`;
    const hVal = Math.round(145 + rng() * 95);

    const drawBlade = (c: CanvasRenderingContext2D, ox: number, oy: number, s: string, w: number) => {
      c.save();
      c.translate(ox, oy);
      c.rotate(angle);
      c.strokeStyle = s;
      c.lineWidth = w;
      c.lineCap = 'round';
      c.beginPath();
      c.moveTo(-len * 0.5, 0);
      c.quadraticCurveTo(0, bend, len * 0.5, 0);
      c.stroke();
      c.restore();
    };

    drawWrapped(ctx, size, x, y, 20, (ox, oy) => {
      drawBlade(ctx, ox + 0.8, oy + 1.1, 'rgba(14, 24, 9, 0.34)', wid + 0.5);
      drawBlade(ctx, ox, oy, strokeCol, wid);
    });
    drawWrapped(hCtx, size, x, y, 20, (ox, oy) => {
      drawBlade(hCtx, ox, oy, `rgb(${hVal},${hVal},${hVal})`, wid + 0.4);
    });
  }

  // Paint 340 crisp trifoliate field clover leaves along the grassy lane margins & center strip
  for (let i = 0; i < 340; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const u = x / size;
    if (Math.min(Math.abs(u - 0.28), Math.abs(u - 0.72)) < 0.08) continue;
    const baseA = rng() * Math.PI * 2;
    const lr = 3.2 + rng() * 2.6;
    drawWrapped(ctx, size, x, y, 12, (ox, oy) => {
      for (let k = 0; k < 3; k++) {
        const a = baseA + (k * Math.PI * 2) / 3;
        ctx.fillStyle = k === 0 ? 'rgba(66, 112, 36, 0.88)' : 'rgba(82, 130, 44, 0.86)';
        ctx.beginPath();
        ctx.ellipse(ox + Math.cos(a) * lr * 0.9, oy + Math.sin(a) * lr * 0.9, lr, lr * 0.78, a, 0, Math.PI * 2);
        ctx.fill();
      }
    });
    drawWrapped(hCtx, size, x, y, 12, (ox, oy) => {
      hCtx.fillStyle = 'rgb(218,218,218)';
      hCtx.beginPath();
      hCtx.arc(ox, oy, lr * 1.4, 0, Math.PI * 2);
      hCtx.fill();
    });
  }

  const hData = hCtx.getImageData(0, 0, size, size).data;
  const finalHeight = new Float32Array(size * size);
  for (let i = 0; i < size * size; i++) {
    finalHeight[i] = hData[i * 4] / 255;
  }

  return {
    map: configureTexture(colorCanvas, true, 1, 1, THREE.ClampToEdgeWrapping, THREE.RepeatWrapping),
    normalMap: configureTexture(
      heightToNormalCanvas(finalHeight, size, 2.8),
      false,
      1,
      1,
      THREE.ClampToEdgeWrapping,
      THREE.RepeatWrapping,
    ),
    roughnessMap: configureTexture(
      grayscaleToCanvas(rough, size),
      false,
      1,
      1,
      THREE.ClampToEdgeWrapping,
      THREE.RepeatWrapping,
    ),
  };
}

/** 4. Seamless field meadow grass for outer pasture & distant rolling hills */
function generateFieldGrassTextures(): PBRTextureSet {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const ctx = colorCanvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;

  const height = new Float32Array(size * size);
  const rough = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const i = y * size + x;

      const macro = periodicFbm(u, v, 3, 3, 4, 809);
      const blades = periodicFbm(u, v, 20, 20, 4, 823, 0.58);
      const dryGrass = clamp((macro - 0.55) * 2.2, 0, 1);

      let r = lerp(52, 96, blades);
      let g = lerp(74, 124, blades);
      let b = lerp(31, 52, blades);

      // Sun-cured golden meadow patches
      r = lerp(r, 122, dryGrass * 0.38);
      g = lerp(g, 110, dryGrass * 0.35);
      b = lerp(b, 58, dryGrass * 0.32);

      const idx = i * 4;
      data[idx] = clamp(Math.round(r), 0, 255);
      data[idx + 1] = clamp(Math.round(g), 0, 255);
      data[idx + 2] = clamp(Math.round(b), 0, 255);
      data[idx + 3] = 255;

      height[i] = clamp(blades * 0.7 + macro * 0.3, 0, 1);
      rough[i] = clamp(0.84 + dryGrass * 0.1 - blades * 0.08, 0.72, 0.96);
    }
  }
  ctx.putImageData(img, 0, 0);

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 1.9), false),
    roughnessMap: configureTexture(grayscaleToCanvas(rough, size), false),
  };
}

/** 5. Weathered cedar/pine trellis wood posts with grain, drying cracks, knots, and mossy tint */
function generateTrellisWoodTextures(): PBRTextureSet {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const ctx = colorCanvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;

  const height = new Float32Array(size * size);
  const rough = new Float32Array(size * size);

  // Deterministic knot centers in UV space
  const knots = [
    { u: 0.24, v: 0.28, rx: 0.048, ry: 0.09 },
    { u: 0.72, v: 0.64, rx: 0.055, ry: 0.105 },
    { u: 0.48, v: 0.86, rx: 0.036, ry: 0.068 },
  ];

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const i = y * size + x;

      // Warp domain around wood knots
      let duWarp = 0;
      let knotDark = 0;
      for (const k of knots) {
        let du = u - k.u;
        let dv = v - k.v;
        if (du > 0.5) du -= 1;
        if (du < -0.5) du += 1;
        if (dv > 0.5) dv -= 1;
        if (dv < -0.5) dv += 1;
        const dist = Math.sqrt((du / k.rx) ** 2 + (dv / k.ry) ** 2);
        if (dist < 2.2) {
          const infl = Math.exp(-dist * dist * 0.9);
          duWarp += (du >= 0 ? 1 : -1) * infl * 0.045;
        }
        if (dist < 1.0) {
          knotDark = Math.max(knotDark, 1.0 - dist);
        }
      }

      const grainNoise = periodicFbm(u + duWarp, v, 14, 3, 4, 907, 0.55);
      const fineFiber = periodicFbm(u + duWarp, v, 48, 6, 3, 929, 0.58);
      const rings = 0.5 + 0.5 * Math.sin(((u + duWarp) * 18 + grainNoise * 2.8) * Math.PI * 2);

      // Deep vertical drying checks/splits
      const checkNoise = periodicFbm(u, v, 12, 2, 3, 947);
      const checkMask = clamp((0.18 - Math.abs(checkNoise - 0.5)) / 0.18, 0, 1);
      const crack = checkMask > 0.84 ? (checkMask - 0.84) / 0.16 : 0;

      // Silvery weathered sun-bleached streaks + subtle lichen/moss
      const weather = periodicFbm(u, v, 4, 4, 3, 971);
      const mossPatch = clamp((periodicFbm(u, v, 6, 6, 3, 991) - 0.64) * 3.2, 0, 1);

      // Warm weathered cedar/pine base
      let r = lerp(82, 134, rings * 0.6 + fineFiber * 0.4);
      let g = lerp(63, 106, rings * 0.6 + fineFiber * 0.4);
      let b = lerp(45, 78, rings * 0.6 + fineFiber * 0.4);

      // Sun-bleached silver-grey weathering
      const silverMix = clamp((weather - 0.42) * 1.4, 0, 0.55);
      r = lerp(r, 128, silverMix);
      g = lerp(g, 122, silverMix);
      b = lerp(b, 112, silverMix);

      // Dark wood knots
      if (knotDark > 0) {
        r = lerp(r, 44, knotDark * 0.82);
        g = lerp(g, 31, knotDark * 0.82);
        b = lerp(b, 21, knotDark * 0.82);
      }

      // Vertical cracks
      if (crack > 0) {
        r = lerp(r, 24, crack * 0.85);
        g = lerp(g, 18, crack * 0.85);
        b = lerp(b, 13, crack * 0.85);
      }

      // Faint damp lichen/moss flecks
      if (mossPatch > 0) {
        r = lerp(r, 64, mossPatch * 0.35);
        g = lerp(g, 82, mossPatch * 0.42);
        b = lerp(b, 42, mossPatch * 0.35);
      }

      const idx = i * 4;
      data[idx] = clamp(Math.round(r), 0, 255);
      data[idx + 1] = clamp(Math.round(g), 0, 255);
      data[idx + 2] = clamp(Math.round(b), 0, 255);
      data[idx + 3] = 255;

      height[i] = clamp(0.55 + (rings - 0.5) * 0.16 + (fineFiber - 0.5) * 0.24 - crack * 0.55 - knotDark * 0.15, 0, 1);
      rough[i] = clamp(0.76 + crack * 0.2 + mossPatch * 0.12 - rings * 0.08, 0.62, 0.98);
    }
  }
  ctx.putImageData(img, 0, 0);

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 2.8), false),
    roughnessMap: configureTexture(grayscaleToCanvas(rough, size), false),
  };
}

/** 6. Galvanized zinc-spangled trellis steel wire */
function generateGalvanizedWireTextures(): PBRTextureSet {
  const size = 256;
  const colorCanvas = makeCanvas(size);
  const ctx = colorCanvas.getContext('2d')!;
  const img = ctx.createImageData(size, size);
  const data = img.data;

  const height = new Float32Array(size * size);
  const rough = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    const v = y / size;
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const i = y * size + x;

      const spangle = periodicVoronoi(u, v, 14, 14, 1103);
      const streak = periodicFbm(u, v, 4, 24, 3, 1129);
      const base = 152 + spangle.cellId * 52 + (streak - 0.5) * 20;

      const idx = i * 4;
      data[idx] = clamp(Math.round(base), 0, 255);
      data[idx + 1] = clamp(Math.round(base + 3), 0, 255);
      data[idx + 2] = clamp(Math.round(base + 7), 0, 255);
      data[idx + 3] = 255;

      height[i] = clamp(0.5 + (spangle.cellId - 0.5) * 0.2 + (streak - 0.5) * 0.15, 0, 1);
      rough[i] = clamp(0.28 + spangle.cellId * 0.26, 0.22, 0.62);
    }
  }
  ctx.putImageData(img, 0, 0);

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 0.9), false),
    roughnessMap: configureTexture(grayscaleToCanvas(rough, size), false),
  };
}

/** 7. Seamless rich organic leaf-cluster texture for flanking berry rows & distant hedgerow */
function generateDistantFoliageTextures(): PBRTextureSet {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const cCtx = colorCanvas.getContext('2d')!;
  const heightCanvas = makeCanvas(size);
  const hCtx = heightCanvas.getContext('2d')!;
  const roughCanvas = makeCanvas(size);
  const rCtx = roughCanvas.getContext('2d')!;

  const rng = createRng(77213);

  // Lush emerald canopy interior shadow (never crushed black!)
  cCtx.fillStyle = '#1e3f1b';
  cCtx.fillRect(0, 0, size, size);
  hCtx.fillStyle = 'rgb(34,34,34)';
  hCtx.fillRect(0, 0, size, size);
  rCtx.fillStyle = 'rgb(236,236,236)';
  rCtx.fillRect(0, 0, size, size);

  const leafColors = [
    [48, 92, 32],
    [62, 112, 38],
    [78, 130, 44],
    [38, 76, 28],
    [98, 148, 50],
    [54, 100, 36],
    [114, 162, 56],
  ];

  // Paint 1,650 finely scaled overlapping sunlit matte ovate leaves
  for (let i = 0; i < 1650; i++) {
    const x = rng() * size;
    const y = rng() * size;
    const angle = rng() * Math.PI * 2;
    const len = 8 + rng() * 13;
    const wid = len * (0.44 + rng() * 0.16);
    const col = leafColors[Math.floor(rng() * leafColors.length)];
    const layer = i / 1650;
    const shade = 0.72 + layer * 0.38;
    const r = clamp(Math.round(col[0] * shade), 0, 255);
    const g = clamp(Math.round(col[1] * shade), 0, 255);
    const b = clamp(Math.round(col[2] * shade), 0, 255);
    const hVal = Math.round(55 + layer * 175);
    const rVal = Math.round(202 + rng() * 42);

    const drawLeaf = (ctx: CanvasRenderingContext2D, ox: number, oy: number, fill: string, vein: boolean) => {
      ctx.save();
      ctx.translate(ox, oy);
      ctx.rotate(angle);
      ctx.fillStyle = fill;
      ctx.beginPath();
      ctx.moveTo(-len * 0.5, 0);
      ctx.quadraticCurveTo(-len * 0.1, -wid, len * 0.5, 0);
      ctx.quadraticCurveTo(-len * 0.1, wid, -len * 0.5, 0);
      ctx.closePath();
      ctx.fill();
      if (vein) {
        ctx.strokeStyle = `rgba(${Math.min(255, r + 16)},${Math.min(255, g + 20)},${Math.min(255, b + 10)},0.30)`;
        ctx.lineWidth = 0.6;
        ctx.beginPath();
        ctx.moveTo(-len * 0.42, 0);
        ctx.lineTo(len * 0.38, 0);
        ctx.stroke();
      }
      ctx.restore();
    };

    drawWrapped(cCtx, size, x, y, 18, (ox, oy) => {
      drawLeaf(cCtx, ox + 0.8, oy + 1.2, 'rgba(8, 15, 6, 0.38)', false);
      drawLeaf(cCtx, ox, oy, `rgb(${r},${g},${b})`, true);
    });
    drawWrapped(hCtx, size, x, y, 18, (ox, oy) => {
      drawLeaf(hCtx, ox, oy, `rgb(${hVal},${hVal},${hVal})`, false);
    });
    drawWrapped(rCtx, size, x, y, 18, (ox, oy) => {
      drawLeaf(rCtx, ox, oy, `rgb(${rVal},${rVal},${rVal})`, false);
    });
  }

  const hImg = hCtx.getImageData(0, 0, size, size).data;
  const height = new Float32Array(size * size);
  for (let i = 0; i < size * size; i++) {
    height[i] = hImg[i * 4] / 255;
  }

  return {
    map: configureTexture(colorCanvas, true),
    normalMap: configureTexture(heightToNormalCanvas(height, size, 1.35), false),
    roughnessMap: configureTexture(roughCanvas, false),
  };
}

/** 7b. Deeply shaded botanical multi-leaflet raspberry foliage cluster for flanking rows (zero flat paper look!) */
function generateFlankingLeafSprayTextures(): {
  map: THREE.CanvasTexture;
  normalMap: THREE.CanvasTexture;
} {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const cCtx = colorCanvas.getContext('2d')!;
  const heightCanvas = makeCanvas(size);
  const hCtx = heightCanvas.getContext('2d')!;
  cCtx.clearRect(0, 0, size, size);
  hCtx.fillStyle = 'rgb(120,120,120)';
  hCtx.fillRect(0, 0, size, size);

  const rng = createRng(52817);

  // Thin arching sage-olive woody/green lateral stems inside foliage cluster
  const drawStem = (x0: number, y0: number, cx: number, cy: number, x1: number, y1: number, w: number) => {
    cCtx.strokeStyle = '#4e6f31';
    cCtx.lineWidth = w;
    cCtx.lineCap = 'round';
    cCtx.beginPath();
    cCtx.moveTo(x0, y0);
    cCtx.quadraticCurveTo(cx, cy, x1, y1);
    cCtx.stroke();
  };

  drawStem(size * 0.50, size * 0.94, size * 0.48, size * 0.58, size * 0.52, size * 0.18, 4.5);
  drawStem(size * 0.49, size * 0.72, size * 0.30, size * 0.58, size * 0.16, size * 0.44, 3.0);
  drawStem(size * 0.50, size * 0.66, size * 0.70, size * 0.54, size * 0.84, size * 0.40, 3.0);
  drawStem(size * 0.49, size * 0.46, size * 0.32, size * 0.36, size * 0.20, size * 0.26, 2.5);
  drawStem(size * 0.51, size * 0.44, size * 0.68, size * 0.34, size * 0.80, size * 0.24, 2.5);

  // Paint finely doubly-serrated pleated raspberry leaflet with deep shadow & alternating vein pleats
  const drawDetailedLeaflet = (
    cx: number,
    cy: number,
    angle: number,
    len: number,
    wid: number,
    depthLayer: number, // 0 = deep shaded back foliage, 0.5 = mid canopy, 1.0 = sunlit outer leaf
    hBase: number,
  ) => {
    const teeth = 16;
    const traceOutline = (ctx: CanvasRenderingContext2D) => {
      ctx.beginPath();
      ctx.moveTo(0, 0);
      for (let t = 1; t <= teeth; t++) {
        const f = t / teeth;
        const env = Math.sin(Math.pow(f, 0.76) * Math.PI);
        const toothOut = t < teeth ? 1.07 : 1.0;
        const px = f * len;
        const py = -env * wid * toothOut;
        const vx = (f - 0.48 / teeth) * len;
        const vy =
          -Math.sin(Math.pow(Math.max(0.01, f - 0.48 / teeth), 0.76) * Math.PI) * wid * 0.94;
        ctx.lineTo(vx, vy);
        ctx.lineTo(px, py);
      }
      for (let t = teeth - 1; t >= 1; t--) {
        const f = t / teeth;
        const env = Math.sin(Math.pow(f, 0.76) * Math.PI);
        const px = f * len;
        const py = env * wid * 1.07;
        const vx = (f + 0.48 / teeth) * len;
        const vy =
          Math.sin(Math.pow(Math.min(0.99, f + 0.48 / teeth), 0.76) * Math.PI) * wid * 0.94;
        ctx.lineTo(vx, vy);
        ctx.lineTo(px, py);
      }
      ctx.closePath();
    };

    // Realistic Rubus idaeus leaf palette: deep cool emerald shade -> natural mid green -> sunlit olive
    const bR = Math.round(lerp(18, 56, depthLayer) + (rng() - 0.5) * 8);
    const bG = Math.round(lerp(46, 102, depthLayer) + (rng() - 0.5) * 10);
    const bB = Math.round(lerp(22, 34, depthLayer) + (rng() - 0.5) * 6);
    const tR = Math.round(lerp(28, 86, depthLayer) + (rng() - 0.5) * 10);
    const tG = Math.round(lerp(66, 138, depthLayer) + (rng() - 0.5) * 12);
    const tB = Math.round(lerp(28, 42, depthLayer) + (rng() - 0.5) * 6);

    // 1. Cast subtle dark canopy contact shadow onto underlying leaves
    cCtx.save();
    cCtx.translate(cx + 2.5, cy + 4.0);
    cCtx.rotate(angle);
    cCtx.fillStyle = 'rgba(10, 24, 12, 0.42)';
    traceOutline(cCtx);
    cCtx.fill();
    cCtx.restore();

    // 2. Main leaf lamina with base-to-tip & across-midrib shading
    cCtx.save();
    cCtx.translate(cx, cy);
    cCtx.rotate(angle);
    const grad = cCtx.createLinearGradient(0, -wid * 0.6, len, wid * 0.6);
    grad.addColorStop(0, `rgb(${bR},${bG},${bB})`);
    grad.addColorStop(0.55, `rgb(${Math.round((bR + tR) * 0.52)},${Math.round((bG + tG) * 0.54)},${Math.round((bB + tB) * 0.50)})`);
    grad.addColorStop(1, `rgb(${tR},${tG},${tB})`);
    cCtx.fillStyle = grad;
    traceOutline(cCtx);
    cCtx.fill();

    // Clip interior for realistic herringbone pleated ridge highlights & vein groove shadows
    cCtx.clip();

    // Darker shaded half of V-folded leaf blade for authentic 3D depth
    cCtx.fillStyle = 'rgba(12, 30, 14, 0.22)';
    cCtx.fillRect(0, 0, len, wid * 1.2);

    // Alternating pleated lateral vein shadows + sunlit ridge bands
    const numVeins = 8;
    for (let v = 1; v <= numVeins; v++) {
      const f = v / (numVeins + 1.2);
      const sx = f * len;
      const wAt = Math.sin(Math.pow(f, 0.76) * Math.PI) * wid * 1.05;

      // Dark sunken vein groove
      cCtx.strokeStyle = `rgba(${Math.max(8, bR - 14)},${Math.max(20, bG - 22)},${Math.max(10, bB - 8)},0.58)`;
      cCtx.lineWidth = 1.4;
      cCtx.beginPath();
      cCtx.moveTo(sx, 0);
      cCtx.lineTo(sx + len * 0.14, -wAt);
      cCtx.moveTo(sx, 0);
      cCtx.lineTo(sx + len * 0.14, wAt);
      cCtx.stroke();

      // Adjacent sunlit pleated ridge
      cCtx.strokeStyle = `rgba(${Math.min(255, tR + 28)},${Math.min(255, tG + 32)},${Math.min(255, tB + 14)},0.26)`;
      cCtx.lineWidth = 2.2;
      cCtx.beginPath();
      cCtx.moveTo(sx + 2.2, 0);
      cCtx.lineTo(sx + 2.2 + len * 0.14, -wAt);
      cCtx.moveTo(sx + 2.2, 0);
      cCtx.lineTo(sx + 2.2 + len * 0.14, wAt);
      cCtx.stroke();
    }

    // Crisp central midrib
    cCtx.strokeStyle = `rgba(${Math.min(255, tR + 22)},${Math.min(255, tG + 26)},${Math.min(255, tB + 16)},0.62)`;
    cCtx.lineWidth = 1.5;
    cCtx.beginPath();
    cCtx.moveTo(2, 0);
    cCtx.lineTo(len * 0.92, 0);
    cCtx.stroke();
    cCtx.restore();

    // 3. Synchronized height buffer for crisp corrugated tangent-space normals
    hCtx.save();
    hCtx.translate(cx, cy);
    hCtx.rotate(angle);
    hCtx.fillStyle = `rgb(${hBase},${hBase},${hBase})`;
    traceOutline(hCtx);
    hCtx.fill();
    hCtx.strokeStyle = `rgb(${Math.max(30, hBase - 50)},${Math.max(30, hBase - 50)},${Math.max(30, hBase - 50)})`;
    hCtx.lineWidth = 1.8;
    hCtx.beginPath();
    hCtx.moveTo(2, 0);
    hCtx.lineTo(len * 0.92, 0);
    for (let v = 1; v <= numVeins; v++) {
      const f = v / (numVeins + 1.2);
      const sx = f * len;
      const wAt = Math.sin(Math.pow(f, 0.76) * Math.PI) * wid * 0.92;
      hCtx.moveTo(sx, 0);
      hCtx.lineTo(sx + len * 0.14, -wAt);
      hCtx.moveTo(sx, 0);
      hCtx.lineTo(sx + len * 0.14, wAt);
    }
    hCtx.stroke();
    hCtx.restore();
  };

  // Paint 42 dense overlapping compound leaflets from dark interior outward to sunlit perimeter
  const totalLeaflets = 42;
  for (let i = 0; i < totalLeaflets; i++) {
    const t = i / (totalLeaflets - 1); // 0 = back shadow layer -> 1 = sunlit front/upper layer
    // Organic elliptical bush sprig distribution (wider across middle, lacy tapered outer edge)
    const ang = rng() * Math.PI * 2;
    const rad = Math.pow(rng(), 0.65) * lerp(115, 162, t);
    const cx = size * 0.5 + Math.cos(ang) * rad * 1.05;
    const cy = size * 0.54 + Math.sin(ang) * rad * 0.92 - t * 22;
    // Leaflets radiate naturally outward/slightly drooping rather than pointing vertically straight up
    const outAngle = Math.atan2(cy - size * 0.58, cx - size * 0.5) + (rng() - 0.5) * 0.85;
    const len = lerp(74, 108, rng()) * lerp(1.05, 0.82, t * 0.45);
    const wid = len * (0.34 + rng() * 0.08);
    // Upper leaves catch slightly more sun while lower leaves stay rich deep emerald
    const heightSun = clamp(1.0 - cy / size, 0, 1);
    const depthLayer = clamp(t * 0.62 + heightSun * 0.38, 0.05, 0.95);
    drawDetailedLeaflet(cx, cy, outAngle, len, wid, depthLayer, Math.round(95 + t * 145));
  }

  const hImg = hCtx.getImageData(0, 0, size, size).data;
  const height = new Float32Array(size * size);
  for (let i = 0; i < size * size; i++) {
    height[i] = hImg[i * 4] / 255;
  }

  const map = new THREE.CanvasTexture(colorCanvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = THREE.ClampToEdgeWrapping;
  map.wrapT = THREE.ClampToEdgeWrapping;
  map.anisotropy = 4;
  map.needsUpdate = true;

  const normalMap = new THREE.CanvasTexture(heightToNormalCanvas(height, size, 1.9));
  normalMap.colorSpace = THREE.NoColorSpace;
  normalMap.wrapS = THREE.ClampToEdgeWrapping;
  normalMap.wrapT = THREE.ClampToEdgeWrapping;
  normalMap.anisotropy = 4;
  normalMap.needsUpdate = true;

  return { map, normalMap };
}

/** 7c. High-res lacy deciduous woodland tree crown alpha card (ragged broken leafy edge + sky peek holes!) */
function generateTreeCanopyCardTextures(): {
  map: THREE.CanvasTexture;
  normalMap: THREE.CanvasTexture;
} {
  const size = 512;
  const colorCanvas = makeCanvas(size);
  const cCtx = colorCanvas.getContext('2d')!;
  const heightCanvas = makeCanvas(size);
  const hCtx = heightCanvas.getContext('2d')!;
  cCtx.clearRect(0, 0, size, size);
  hCtx.fillStyle = 'rgb(100,100,100)';
  hCtx.fillRect(0, 0, size, size);

  const rng = createRng(91247);

  // 1. Irregular organic woody branching skeleton radiating into asymmetric bough clusters
  const boughTips: Array<{ x: number; y: number; r: number; sun: number }> = [];
  const drawBranch = (
    x: number,
    y: number,
    angle: number,
    len: number,
    w: number,
    depth: number,
  ) => {
    const x2 = x + Math.cos(angle) * len;
    const y2 = y + Math.sin(angle) * len;
    cCtx.strokeStyle = depth === 0 ? '#3a2d22' : '#4a3a2b';
    cCtx.lineWidth = w;
    cCtx.lineCap = 'round';
    cCtx.beginPath();
    cCtx.moveTo(x, y);
    cCtx.lineTo(x2, y2);
    cCtx.stroke();

    if (depth >= 1) {
      const sunFactor = clamp(1.0 - (y2 / size) * 1.08, 0, 1);
      boughTips.push({
        x: x2,
        y: y2,
        r: depth === 1 ? 58 + rng() * 34 : 36 + rng() * 32,
        sun: sunFactor,
      });
    }
    if (depth >= 2) return;

    const children = depth === 0 ? 5 : 3;
    for (let i = 0; i < children; i++) {
      const spread = depth === 0 ? lerp(-1.35, 1.35, i / (children - 1)) : lerp(-0.95, 0.95, i / (children - 1));
      const childA = angle + spread + (rng() - 0.5) * 0.35;
      const childLen = len * (0.58 + rng() * 0.32);
      const startFrac = depth === 0 ? 0.45 + rng() * 0.55 : 0.65 + rng() * 0.35;
      drawBranch(
        lerp(x, x2, startFrac),
        lerp(y, y2, startFrac),
        childA,
        childLen,
        w * 0.58,
        depth + 1,
      );
    }
  };

  drawBranch(size * 0.50, size * 0.96, -Math.PI * 0.5 + (rng() - 0.5) * 0.12, size * 0.36, 13, 0);

  // 2. Paint 580+ irregular deciduous leaf sub-clusters around bough tips leaving natural lacy sky-gaps at edges!
  const drawLeafSubCluster = (
    cx: number,
    cy: number,
    sun: number,
    scale: number,
    layer: number,
  ) => {
    const numLeaves = 6 + Math.floor(rng() * 6);
    // Deep forest shaded underside (#162b19) -> rich woodland mid (#264927) -> sunlit upper olive (#4c7036..#6a9044)
    const rBase = lerp(22, 82, sun) * (0.78 + layer * 0.32);
    const gBase = lerp(43, 124, sun) * (0.78 + layer * 0.32);
    const bBase = lerp(25, 52, sun) * (0.78 + layer * 0.32);
    const hVal = Math.round(70 + layer * 165);

    for (let l = 0; l < numLeaves; l++) {
      const a = rng() * Math.PI * 2;
      const dist = rng() * 14 * scale;
      const lx = cx + Math.cos(a) * dist;
      const ly = cy + Math.sin(a) * dist;
      // Stay cleanly inside canvas margin so quad borders never clip straight lines!
      if (lx < 16 || lx > size - 16 || ly < 16 || ly > size - 24) continue;
      const lr = (5.5 + rng() * 7.5) * scale;
      const lw = lr * (0.55 + rng() * 0.25);
      const rot = rng() * Math.PI * 2;
      const jitter = 0.86 + rng() * 0.28;

      const r = clamp(Math.round(rBase * jitter), 14, 210);
      const g = clamp(Math.round(gBase * jitter), 28, 225);
      const b = clamp(Math.round(bBase * jitter), 16, 140);

      cCtx.save();
      cCtx.translate(lx, ly);
      cCtx.rotate(rot);
      cCtx.fillStyle = `rgb(${r},${g},${b})`;
      cCtx.beginPath();
      cCtx.ellipse(0, 0, lr, lw, 0, 0, Math.PI * 2);
      cCtx.fill();
      cCtx.restore();

      hCtx.save();
      hCtx.translate(lx, ly);
      hCtx.rotate(rot);
      hCtx.fillStyle = `rgb(${hVal},${hVal},${hVal})`;
      hCtx.beginPath();
      hCtx.ellipse(0, 0, lr, lw, 0, 0, Math.PI * 2);
      hCtx.fill();
      hCtx.restore();
    }
  };

  // Layer 1: Shaded deep forest interior foliage tufts around boughs
  for (const tip of boughTips) {
    const tufts = 14 + Math.floor(rng() * 10);
    for (let k = 0; k < tufts; k++) {
      const a = rng() * Math.PI * 2;
      const d = Math.pow(rng(), 0.72) * tip.r;
      const x = tip.x + Math.cos(a) * d;
      const y = tip.y + Math.sin(a) * d * 0.85;
      const localSun = clamp(tip.sun * 0.55 + (1 - y / size) * 0.25 - 0.18, 0, 0.75);
      drawLeafSubCluster(x, y, localSun, 0.85 + rng() * 0.45, 0.25);
    }
  }

  // Layer 2: Sunlit ragged outer leafy branch tips (creating irregular broken skyline silhouette!)
  for (const tip of boughTips) {
    const tufts = 12 + Math.floor(rng() * 9);
    for (let k = 0; k < tufts; k++) {
      const a = rng() * Math.PI * 2;
      const d = Math.pow(rng(), 0.58) * (tip.r * 1.18);
      const x = tip.x + Math.cos(a) * d;
      const y = tip.y + Math.sin(a) * d * 0.82 - 8;
      const localSun = clamp(tip.sun * 0.65 + (1 - y / size) * 0.45 + (rng() - 0.5) * 0.2, 0.15, 1.0);
      drawLeafSubCluster(x, y, localSun, 0.68 + rng() * 0.48, 0.85);
    }
  }

  const hImg = hCtx.getImageData(0, 0, size, size).data;
  const height = new Float32Array(size * size);
  for (let i = 0; i < size * size; i++) {
    height[i] = hImg[i * 4] / 255;
  }

  const map = new THREE.CanvasTexture(colorCanvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = THREE.ClampToEdgeWrapping;
  map.wrapT = THREE.ClampToEdgeWrapping;
  map.anisotropy = 4;
  map.needsUpdate = true;

  const normalMap = new THREE.CanvasTexture(heightToNormalCanvas(height, size, 1.4));
  normalMap.colorSpace = THREE.NoColorSpace;
  normalMap.wrapS = THREE.ClampToEdgeWrapping;
  normalMap.wrapT = THREE.ClampToEdgeWrapping;
  normalMap.anisotropy = 4;
  normalMap.needsUpdate = true;

  return { map, normalMap };
}

/** 8. Crisp 512px alpha-cutout multi-blade field grass, clover & straw weed tuft card */
function generateWeedTuftTexture(): THREE.CanvasTexture {
  const size = 512;
  const canvas = makeCanvas(size);
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, size, size);

  const rng = createRng(99311);

  // 58 crisp tapered curved field grass blades & golden straw stalks radiating naturally from base
  for (let i = 0; i < 58; i++) {
    const baseX = size * (0.22 + rng() * 0.56);
    const baseY = size * 0.99;
    const spread = (baseX / size - 0.5) * 1.95 + (rng() - 0.5) * 0.78;
    const height = size * (0.34 + rng() * 0.58);
    const tipX = baseX + spread * height * 0.62;
    const tipY = baseY - height;
    const ctrlX = baseX + spread * height * 0.24;
    const ctrlY = baseY - height * 0.54;
    const width = 4.2 + rng() * 6.5;

    const isDry = rng() < 0.18;
    const grad = ctx.createLinearGradient(baseX, baseY, tipX, tipY);
    if (isDry) {
      grad.addColorStop(0, '#5a4626');
      grad.addColorStop(0.55, '#9d8246');
      grad.addColorStop(1, '#d0b872');
    } else {
      grad.addColorStop(0, '#1f3414');
      grad.addColorStop(0.45, '#3e6222');
      grad.addColorStop(1, '#7ca23c');
    }

    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(baseX - width * 0.5, baseY);
    ctx.quadraticCurveTo(ctrlX - width * 0.24, ctrlY, tipX, tipY);
    ctx.quadraticCurveTo(ctrlX + width * 0.24, ctrlY, baseX + width * 0.5, baseY);
    ctx.closePath();
    ctx.fill();
  }

  // 12 trifoliate clover stems + occasional tiny creamy-white clover blossoms
  for (let i = 0; i < 12; i++) {
    const baseX = size * (0.26 + rng() * 0.48);
    const baseY = size * 0.98;
    const tipX = baseX + (rng() - 0.5) * 168;
    const tipY = size * (0.48 + rng() * 0.32);

    ctx.strokeStyle = '#36521e';
    ctx.lineWidth = 3.2;
    ctx.beginPath();
    ctx.moveTo(baseX, baseY);
    ctx.quadraticCurveTo((baseX + tipX) * 0.5, (baseY + tipY) * 0.52, tipX, tipY);
    ctx.stroke();

    for (let l = 0; l < 3; l++) {
      const a = (l / 3) * Math.PI * 2 + rng() * 0.4;
      const lx = tipX + Math.cos(a) * 14;
      const ly = tipY + Math.sin(a) * 14;
      ctx.fillStyle = l === 0 ? '#416924' : '#588230';
      ctx.beginPath();
      ctx.ellipse(lx, ly, 14, 10.5, a, 0, Math.PI * 2);
      ctx.fill();
    }

    // Subtle white field clover flower head on 25% of stems
    if (rng() < 0.25) {
      const fx = tipX + (rng() - 0.5) * 18;
      const fy = tipY - 14 - rng() * 14;
      ctx.fillStyle = '#edf0df';
      ctx.beginPath();
      ctx.arc(fx, fy, 7.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export function createEnvironmentTextures(): EnvironmentTextureBundle {
  const soil = generateSoilTextures();
  const mulch = generateMulchTextures();
  const laneTrack = generateLaneTrackTextures();
  const fieldGrass = generateFieldGrassTextures();
  const trellisWood = generateTrellisWoodTextures();
  const galvanizedWire = generateGalvanizedWireTextures();
  const distantFoliage = generateDistantFoliageTextures();
  const leafSpray = generateFlankingLeafSprayTextures();
  const treeCanopy = generateTreeCanopyCardTextures();
  const weedTuftMap = generateWeedTuftTexture();

  const sets = [soil, mulch, laneTrack, fieldGrass, trellisWood, galvanizedWire, distantFoliage];

  return {
    soil,
    mulch,
    laneTrack,
    fieldGrass,
    trellisWood,
    galvanizedWire,
    distantFoliage,
    flankingLeafSprayMap: leafSpray.map,
    flankingLeafSprayNormal: leafSpray.normalMap,
    treeCanopyCardMap: treeCanopy.map,
    treeCanopyCardNormal: treeCanopy.normalMap,
    weedTuftMap,
    dispose: () => {
      for (const s of sets) {
        s.map.dispose();
        s.normalMap.dispose();
        s.roughnessMap.dispose();
        s.aoMap?.dispose();
      }
      leafSpray.map.dispose();
      leafSpray.normalMap.dispose();
      treeCanopy.map.dispose();
      treeCanopy.normalMap.dispose();
      weedTuftMap.dispose();
    },
  };
}
