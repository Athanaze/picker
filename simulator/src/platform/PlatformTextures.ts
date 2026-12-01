import * as THREE from 'three';

export interface PBRTextureSet {
  map: THREE.CanvasTexture;
  normalMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
}

export interface PlatformTexturePack {
  carbonFiber: PBRTextureSet;
  anodizedAluminum: PBRTextureSet;
  silverAluminum: PBRTextureSet;
  fdmPetgDark: PBRTextureSet;
  knobbyTire: PBRTextureSet;
  pawRubber: PBRTextureSet;
  cratePlastic: PBRTextureSet;
  foamLiner: PBRTextureSet;
  motorFace: THREE.CanvasTexture;
  crateStencil: THREE.CanvasTexture;
  chassisBadgeQuadruped: THREE.CanvasTexture;
  chassisBadgeRover: THREE.CanvasTexture;
  batteryLabel: THREE.CanvasTexture;
  dispose: () => void;
}

/** Deterministic PRNG (Mulberry32) so procedural textures are crisp and reproducible. */
function createRng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeCanvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    throw new Error('Failed to create 2D canvas context for procedural platform textures');
  }
  return [canvas, ctx];
}

/** Converts a scalar heightfield (0..1 float array) into a tangent-space normal map canvas. */
function heightFieldToNormalCanvas(
  heights: Float32Array,
  w: number,
  h: number,
  strength: number,
): HTMLCanvasElement {
  const [canvas, ctx] = makeCanvas(w, h);
  const img = ctx.createImageData(w, h);
  const data = img.data;

  for (let y = 0; y < h; y++) {
    const ym = (y - 1 + h) % h;
    const yp = (y + 1) % h;
    for (let x = 0; x < w; x++) {
      const xm = (x - 1 + w) % w;
      const xp = (x + 1) % w;

      const dx = (heights[y * w + xp] - heights[y * w + xm]) * strength;
      const dy = (heights[yp * w + x] - heights[ym * w + x]) * strength;

      let nx = -dx;
      let ny = -dy;
      let nz = 1.0;
      const invLen = 1.0 / Math.hypot(nx, ny, nz);
      nx *= invLen;
      ny *= invLen;
      nz *= invLen;

      const idx = (y * w + x) * 4;
      data[idx] = Math.round((nx * 0.5 + 0.5) * 255);
      data[idx + 1] = Math.round((ny * 0.5 + 0.5) * 255);
      data[idx + 2] = Math.round((nz * 0.5 + 0.5) * 255);
      data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

function configureTexture(
  canvas: HTMLCanvasElement,
  repeatX: number,
  repeatY: number,
  isColor: boolean,
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.anisotropy = 8;
  tex.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * 1. Fine Aerospace 3K 2x2 Twill Woven Carbon Fiber (512px, tight micro-tow scale).
 */
function createCarbonFiberTextures(): PBRTextureSet {
  const size = 512;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(101);

  const cell = 8; // 64 fine tows per tile

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const cx = Math.floor(x / cell);
      const cy = Math.floor(y / cell);
      const u = (x % cell) / cell;
      const v = (y % cell) / cell;

      const twillPhase = (cx + cy) % 4;
      const isWarp = twillPhase < 2;

      const along = isWarp ? v : u;
      const across = isWarp ? u : v;
      const crown = Math.sin(across * Math.PI);
      const arch = 0.72 + 0.28 * Math.sin(along * Math.PI);
      const microStrand = Math.sin((isWarp ? x : y) * 3.14159) * 0.03;
      const gapMask = across < 0.09 || across > 0.91 ? 0.62 : 1.0;

      const hVal = Math.max(0, Math.min(1, 0.35 + crown * arch * gapMask * 0.55 + microStrand));
      heights[y * size + x] = hVal;

      const baseTone = isWarp ? 42 : 30;
      const highlight = crown * (isWarp ? 22 : 13) * arch;
      const noise = (rng() - 0.5) * 3;
      const lum = Math.max(18, Math.min(78, (baseTone + highlight) * gapMask + noise));

      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.round(lum * 0.97);
      diffImg.data[idx + 1] = Math.round(lum * 0.99);
      diffImg.data[idx + 2] = Math.round(lum * 1.03);
      diffImg.data[idx + 3] = 255;

      const rVal = Math.round(
        Math.max(82, Math.min(176, (isWarp ? 104 : 134) + (1 - crown) * 28 + (1 - gapMask) * 24)),
      );
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 0.95);

  return {
    map: configureTexture(diffCanvas, 6, 6, true),
    normalMap: configureTexture(normCanvas, 6, 6, false),
    roughnessMap: configureTexture(roughCanvas, 6, 6, false),
  };
}

/** 2. Brushed CNC / Extruded Anodized Aluminum. */
function createBrushedAluminumTextures(
  baseRgb: [number, number, number],
  seed: number,
  repeatX = 2,
  repeatY = 2,
): PBRTextureSet {
  const size = 512;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(seed);

  const rowBias = new Float32Array(size);
  for (let y = 0; y < size; y++) {
    rowBias[y] = (rng() - 0.5) * 0.55 + Math.sin(y * 0.38) * 0.18;
  }

  for (let y = 0; y < size; y++) {
    let streak = rowBias[y];
    for (let x = 0; x < size; x++) {
      streak = streak * 0.94 + (rng() - 0.5) * 0.13;
      const fine = (rng() - 0.5) * 0.06;
      const h = Math.max(0, Math.min(1, 0.5 + streak * 0.36 + fine));
      heights[y * size + x] = h;

      const delta = (h - 0.5) * 24;
      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.max(0, Math.min(255, Math.round(baseRgb[0] + delta)));
      diffImg.data[idx + 1] = Math.max(0, Math.min(255, Math.round(baseRgb[1] + delta)));
      diffImg.data[idx + 2] = Math.max(0, Math.min(255, Math.round(baseRgb[2] + delta * 1.04)));
      diffImg.data[idx + 3] = 255;

      const rVal = Math.max(66, Math.min(165, Math.round(106 + (0.5 - h) * 48)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 1.15);

  return {
    map: configureTexture(diffCanvas, repeatX, repeatY, true),
    normalMap: configureTexture(normCanvas, repeatX, repeatY, false),
    roughnessMap: configureTexture(roughCanvas, repeatX, repeatY, false),
  };
}

/** 3. Matte FDM 3D-Printed PETG/PLA Shrouds. */
function createFdmPetgTextures(): PBRTextureSet {
  const size = 512;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(303);

  for (let y = 0; y < size; y++) {
    const layerRidge = Math.sin((y / 4.2) * Math.PI * 2);
    const layerJitter = (rng() - 0.5) * 0.11;
    for (let x = 0; x < size; x++) {
      const micro = (rng() - 0.5) * 0.13;
      const wobble = Math.sin(x * 0.06 + y * 0.12) * 0.04;
      const h = Math.max(0, Math.min(1, 0.5 + layerRidge * 0.22 + layerJitter + micro + wobble));
      heights[y * size + x] = h;

      const base = 44 + (h - 0.5) * 12;
      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.round(base);
      diffImg.data[idx + 1] = Math.round(base + 1);
      diffImg.data[idx + 2] = Math.round(base + 3);
      diffImg.data[idx + 3] = 255;

      const rVal = Math.max(150, Math.min(228, Math.round(186 - layerRidge * 16 + micro * 28)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 1.35);

  return {
    map: configureTexture(diffCanvas, 3, 3, true),
    normalMap: configureTexture(normCanvas, 3, 3, false),
    roughnessMap: configureTexture(roughCanvas, 3, 3, false),
  };
}

/** 4. Chunky Agricultural Knobby Tire Rubber with farm-soil groove weathering. */
function createKnobbyTireTextures(): PBRTextureSet {
  const w = 512;
  const h = 256;
  const [diffCanvas, diffCtx] = makeCanvas(w, h);
  const [roughCanvas, roughCtx] = makeCanvas(w, h);
  const diffImg = diffCtx.createImageData(w, h);
  const roughImg = roughCtx.createImageData(w, h);
  const heights = new Float32Array(w * h);
  const rng = createRng(404);

  const numLugs = 14;

  for (let y = 0; y < h; y++) {
    const across = y / h;
    const distCenter = Math.abs(across - 0.5) * 2.0;
    const sideSign = across < 0.5 ? 0.0 : 0.5;
    const centerChannel = distCenter < 0.1 ? 0.25 : 1.0;
    const shoulderMask = distCenter > 0.94 ? 0.3 : 1.0;

    for (let x = 0; x < w; x++) {
      const around = x / w;
      const chevronPhase = (around * numLugs + distCenter * 0.65 + sideSign) % 1.0;

      const inLugBand = chevronPhase > 0.14 && chevronPhase < 0.64;
      const lugSoft = inLugBand
        ? Math.min(1, Math.min((chevronPhase - 0.14) * 10, (0.64 - chevronPhase) * 10))
        : 0;

      const sipe =
        Math.abs(chevronPhase - 0.39) < 0.025 && distCenter > 0.25 && distCenter < 0.8 ? 0.45 : 1.0;
      const grain = (rng() - 0.5) * 0.09;

      const lugHeight = lugSoft * centerChannel * shoulderMask * sipe;
      const hVal = Math.max(0, Math.min(1, 0.12 + lugHeight * 0.82 + grain));
      heights[y * w + x] = hVal;

      const dustMix = Math.max(0, 1.0 - lugHeight * 1.32) * (0.38 + rng() * 0.15);
      const rubberBase = 30 + lugHeight * 15 + (rng() - 0.5) * 5;
      const r = rubberBase * (1 - dustMix) + 96 * dustMix;
      const g = rubberBase * (1 - dustMix) + 77 * dustMix;
      const b = rubberBase * (1 - dustMix) + 59 * dustMix;

      const idx = (y * w + x) * 4;
      diffImg.data[idx] = Math.max(0, Math.min(255, Math.round(r)));
      diffImg.data[idx + 1] = Math.max(0, Math.min(255, Math.round(g)));
      diffImg.data[idx + 2] = Math.max(0, Math.min(255, Math.round(b)));
      diffImg.data[idx + 3] = 255;

      const rVal = Math.round(Math.max(165, Math.min(248, 234 - lugHeight * 36 + dustMix * 30)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, w, h, 4.2);

  return {
    map: configureTexture(diffCanvas, 1, 1, true),
    normalMap: configureTexture(normCanvas, 1, 1, false),
    roughnessMap: configureTexture(roughCanvas, 1, 1, false),
  };
}

/**
 * 5. Treaded Quadruped Paw Pad Rubber with molded traction ribs & subtle farm-soil weathering
 * on the lower ground-contact hemisphere (v=0..0.48 on SphereGeometry).
 */
function createPawRubberTextures(): PBRTextureSet {
  const size = 256;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(477);

  for (let y = 0; y < size; y++) {
    // SphereGeometry V=0 at bottom pole, V=1 at top pole (Canvas y=0 is top -> V=1)
    const latFromBottom = 1.0 - y / size; // 0 at bottom ground contact, 1 at top collar
    const treadRing = Math.sin(latFromBottom * Math.PI * 16) > -0.25 ? 1.0 : 0.25;
    // Organic farm-soil dust ring coating the lower contact hemisphere
    const dustBand = Math.max(0, 1.0 - Math.pow(latFromBottom / 0.56, 1.6));

    for (let x = 0; x < size; x++) {
      const u = x / size;
      const radialSipe = Math.sin(u * Math.PI * 24) > -0.45 ? 1.0 : 0.35;
      const lug = latFromBottom < 0.72 ? treadRing * radialSipe : 0.78;
      const grain = (rng() - 0.5) * 0.1;
      const hVal = Math.max(0, Math.min(1, 0.25 + lug * 0.65 + grain));
      heights[y * size + x] = hVal;

      const patchNoise = 0.65 + 0.35 * Math.sin(u * Math.PI * 10 + latFromBottom * 9) * Math.cos(u * 14);
      const soilMix = Math.min(0.68, dustBand * patchNoise * (1.15 - lug * 0.45));
      const rubberBase = 26 + lug * 14 + (rng() - 0.5) * 5;

      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.round(rubberBase * (1 - soilMix) + 106 * soilMix);
      diffImg.data[idx + 1] = Math.round(rubberBase * (1 - soilMix) + 84 * soilMix);
      diffImg.data[idx + 2] = Math.round(rubberBase * (1 - soilMix) + 64 * soilMix);
      diffImg.data[idx + 3] = 255;

      const rVal = Math.max(180, Math.min(252, Math.round(222 - lug * 18 + soilMix * 36)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 3.0);

  return {
    map: configureTexture(diffCanvas, 1, 1, true),
    normalMap: configureTexture(normCanvas, 1, 1, false),
    roughnessMap: configureTexture(roughCanvas, 1, 1, false),
  };
}

/** 6. Agricultural Food-Safe Dark Forest-Green HDPE Harvest Crate Plastic. */
function createCratePlasticTextures(): PBRTextureSet {
  const size = 512;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(505);

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const stipple =
        Math.sin(x * 0.72) * Math.cos(y * 0.72) * 0.12 +
        Math.sin((x + y) * 0.34) * 0.06 +
        (rng() - 0.5) * 0.14;
      const moldRib = Math.abs((y % 48) - 24) < 2 ? 0.12 : 0;
      const hVal = Math.max(0, Math.min(1, 0.5 + stipple + moldRib));
      heights[y * size + x] = hVal;

      const vShift = (hVal - 0.5) * 16;
      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.max(0, Math.min(255, Math.round(35 + vShift * 0.7)));
      diffImg.data[idx + 1] = Math.max(0, Math.min(255, Math.round(84 + vShift)));
      diffImg.data[idx + 2] = Math.max(0, Math.min(255, Math.round(54 + vShift * 0.8)));
      diffImg.data[idx + 3] = 255;

      const rVal = Math.max(135, Math.min(206, Math.round(166 - moldRib * 36 + (rng() - 0.5) * 16)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 1.45);

  return {
    map: configureTexture(diffCanvas, 2, 2, true),
    normalMap: configureTexture(normCanvas, 2, 2, false),
    roughnessMap: configureTexture(roughCanvas, 2, 2, false),
  };
}

/** 7. Cushioned Dark Charcoal EVA / Neoprene Berry-Protection Foam Liner (micro-cell quilted dimples). */
function createFoamLinerTextures(): PBRTextureSet {
  const size = 512;
  const [diffCanvas, diffCtx] = makeCanvas(size, size);
  const [roughCanvas, roughCtx] = makeCanvas(size, size);
  const diffImg = diffCtx.createImageData(size, size);
  const roughImg = roughCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);
  const rng = createRng(606);

  const period = 24;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const waveA = Math.sin(((x + y) / period) * Math.PI * 2);
      const waveB = Math.sin(((x - y) / period) * Math.PI * 2);
      const cushion = 0.5 + 0.34 * waveA * waveB;
      const pore = rng() < 0.11 ? -0.18 : (rng() - 0.5) * 0.11;
      const hVal = Math.max(0, Math.min(1, cushion + pore));
      heights[y * size + x] = hVal;

      const base = 32 + hVal * 28;
      const idx = (y * size + x) * 4;
      diffImg.data[idx] = Math.round(base * 0.96);
      diffImg.data[idx + 1] = Math.round(base * 1.0);
      diffImg.data[idx + 2] = Math.round(base * 1.05);
      diffImg.data[idx + 3] = 255;

      const rVal = Math.max(208, Math.min(252, Math.round(232 + (1 - hVal) * 18 + (rng() - 0.5) * 12)));
      roughImg.data[idx] = rVal;
      roughImg.data[idx + 1] = rVal;
      roughImg.data[idx + 2] = rVal;
      roughImg.data[idx + 3] = 255;
    }
  }

  diffCtx.putImageData(diffImg, 0, 0);
  roughCtx.putImageData(roughImg, 0, 0);
  const normCanvas = heightFieldToNormalCanvas(heights, size, size, 2.8);

  return {
    map: configureTexture(diffCanvas, 3, 2, true),
    normalMap: configureTexture(normCanvas, 3, 2, false),
    roughnessMap: configureTexture(roughCanvas, 3, 2, false),
  };
}

/** 8. Concentric CNC-Turned Radial QDD Brushless Actuator End-Cap Texture. */
function createMotorFaceTexture(): THREE.CanvasTexture {
  const size = 256;
  const [canvas, ctx] = makeCanvas(size, size);
  const cx = size * 0.5;
  const cy = size * 0.5;

  // Base lathe-turned aluminum gradient
  const grad = ctx.createRadialGradient(cx, cy, 4, cx, cy, size * 0.5);
  grad.addColorStop(0.0, '#3a414b');
  grad.addColorStop(0.24, '#242a32');
  grad.addColorStop(0.32, '#8b95a3');
  grad.addColorStop(0.68, '#b4bdc9');
  grad.addColorStop(0.86, '#697482');
  grad.addColorStop(1.0, '#2e353f');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);

  // Fine concentric CNC lathe grooves
  for (let r = 12; r < size * 0.49; r += 3) {
    ctx.strokeStyle = r % 6 === 0 ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.14)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.stroke();
  }

  // 6 machined radial cooling slots
  ctx.save();
  ctx.translate(cx, cy);
  for (let i = 0; i < 6; i++) {
    ctx.rotate(Math.PI / 3);
    ctx.fillStyle = '#1b1f26';
    ctx.beginPath();
    ctx.roundRect(42, -5, 24, 10, 4);
    ctx.fill();
    // Subtle copper winding glimpse inside slot
    ctx.fillStyle = '#9c5628';
    ctx.fillRect(46, -2, 16, 4);
  }
  ctx.restore();

  // Center green anodized bearing dust cap + laser ring
  ctx.fillStyle = '#1e7b50';
  ctx.beginPath();
  ctx.arc(cx, cy, 24, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = '#d0dae5';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(cx, cy, 25, 0, Math.PI * 2);
  ctx.stroke();

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

/** 9. Subtle Molded Agricultural Harvest Crate Side Stencil Plaque. */
function createCrateStencilTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 64);
  ctx.fillStyle = '#245235';
  ctx.fillRect(0, 0, 256, 64);

  ctx.strokeStyle = '#38754e';
  ctx.lineWidth = 2;
  ctx.strokeRect(4, 4, 248, 56);

  ctx.fillStyle = '#b4d6bd';
  ctx.font = 'bold 17px monospace';
  ctx.textBaseline = 'middle';
  ctx.fillText('RUBUS-01 · FOOD GRADE', 16, 23);

  ctx.fillStyle = '#7ba889';
  ctx.font = '600 13px monospace';
  ctx.fillText('HDPE VENTED · EVA LINED', 16, 44);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/** Crisp chassis side nameplate badge (AgriPup-Q12 or LeRover-4WD). */
function createChassisBadgeTexture(
  title: string,
  subtitle: string,
  accentHex: string,
): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(512, 128);
  ctx.fillStyle = '#1b1f25';
  ctx.fillRect(0, 0, 512, 128);

  ctx.strokeStyle = '#3f4854';
  ctx.lineWidth = 4;
  ctx.strokeRect(4, 4, 504, 120);

  ctx.fillStyle = accentHex;
  ctx.fillRect(14, 16, 12, 96);

  ctx.fillStyle = '#f0f5fa';
  ctx.font = 'bold 46px monospace';
  ctx.textBaseline = 'middle';
  ctx.fillText(title, 42, 48);

  ctx.fillStyle = '#a4b2c2';
  ctx.font = '600 21px monospace';
  ctx.fillText(subtitle, 44, 92);

  ctx.strokeStyle = accentHex;
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(462, 64, 24, 0, Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = accentHex;
  ctx.font = 'bold 18px monospace';
  ctx.textAlign = 'center';
  ctx.fillText('AG', 462, 66);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

/** Realistic 6S 5000mAh LiPo battery pack top/side spec label. */
function createBatteryLabelTexture(): THREE.CanvasTexture {
  const [canvas, ctx] = makeCanvas(256, 128);
  ctx.fillStyle = '#1f2329';
  ctx.fillRect(0, 0, 256, 128);

  ctx.fillStyle = '#d98a1c';
  ctx.fillRect(0, 0, 256, 26);
  ctx.fillStyle = '#111';
  ctx.font = 'bold 16px monospace';
  ctx.fillText('6S LiPo 22.2V · 5000mAh', 12, 18);

  ctx.fillStyle = '#dce5ee';
  ctx.font = 'bold 24px monospace';
  ctx.fillText('FIELD PACK 111Wh', 12, 62);

  ctx.fillStyle = '#97a8ba';
  ctx.font = '14px monospace';
  ctx.fillText('MAX 25C · BMS PROTECTED', 12, 92);
  ctx.fillText('XT60 · BALANCE 6S', 12, 112);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

let cachedPack: PlatformTexturePack | null = null;

/** Creates (or returns cached) procedural PBR texture pack for all mobile platform & harvest bin materials. */
export function createPlatformTexturePack(): PlatformTexturePack {
  if (cachedPack) return cachedPack;

  const carbonFiber = createCarbonFiberTextures();
  const anodizedAluminum = createBrushedAluminumTextures([84, 92, 102], 201, 2, 2);
  const silverAluminum = createBrushedAluminumTextures([186, 192, 200], 202, 2, 2);
  const fdmPetgDark = createFdmPetgTextures();
  const knobbyTire = createKnobbyTireTextures();
  const pawRubber = createPawRubberTextures();
  const cratePlastic = createCratePlasticTextures();
  const foamLiner = createFoamLinerTextures();
  const motorFace = createMotorFaceTexture();
  const crateStencil = createCrateStencilTexture();
  const chassisBadgeQuadruped = createChassisBadgeTexture(
    'AGRIPUP-Q12',
    '12-DOF QDD · 4.0kg PAYLOAD · DIY $950',
    '#2ec27e',
  );
  const chassisBadgeRover = createChassisBadgeTexture(
    'LEROVER-4WD',
    '4WD ROCKER · 8.0kg PAYLOAD · DIY $340',
    '#f5a623',
  );
  const batteryLabel = createBatteryLabelTexture();

  const disposeSet = (s: PBRTextureSet) => {
    s.map.dispose();
    s.normalMap.dispose();
    s.roughnessMap.dispose();
  };

  cachedPack = {
    carbonFiber,
    anodizedAluminum,
    silverAluminum,
    fdmPetgDark,
    knobbyTire,
    pawRubber,
    cratePlastic,
    foamLiner,
    motorFace,
    crateStencil,
    chassisBadgeQuadruped,
    chassisBadgeRover,
    batteryLabel,
    dispose: () => {
      disposeSet(carbonFiber);
      disposeSet(anodizedAluminum);
      disposeSet(silverAluminum);
      disposeSet(fdmPetgDark);
      disposeSet(knobbyTire);
      disposeSet(pawRubber);
      disposeSet(cratePlastic);
      disposeSet(foamLiner);
      motorFace.dispose();
      crateStencil.dispose();
      chassisBadgeQuadruped.dispose();
      chassisBadgeRover.dispose();
      batteryLabel.dispose();
      cachedPack = null;
    },
  };

  return cachedPack;
}
