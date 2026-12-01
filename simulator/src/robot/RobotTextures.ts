import * as THREE from 'three';

/**
 * Procedural PBR Texture & Material Suite for SO-101 Arm, Wrist Adapter,
 * and Pollen Robotics Amazing Hand.
 *
 * Matches the real matte-black FDM 3D-printed PLA/PETG SO-101 arm in the
 * reference photos (subtle layer lines, recessed screw-grid brackets,
 * Feetech STS3215 servo housings, Waveshare bus PCB, LeRobot cartoon mascot
 * decal sticker, red/white/black harnesses) and the two-material Amazing Hand
 * (matte dark-grey rigid skeleton + soft grippy matte-teal TPU shells).
 */

export interface RobotMaterialLibrary {
  so101BlackPLA: THREE.MeshStandardMaterial;
  so101GridBracket: THREE.MeshStandardMaterial;
  servoHousingDark: THREE.MeshStandardMaterial;
  servoHornMetal: THREE.MeshStandardMaterial;
  stainlessBolt: THREE.MeshStandardMaterial;
  brassAccent: THREE.MeshStandardMaterial;
  lerobotSticker: THREE.MeshStandardMaterial;
  pcbBoard: THREE.MeshStandardMaterial;
  jstWhitePlastic: THREE.MeshStandardMaterial;
  pinHeaderYellow: THREE.MeshStandardMaterial;
  wireRed: THREE.MeshStandardMaterial;
  wireWhite: THREE.MeshStandardMaterial;
  wireBlack: THREE.MeshStandardMaterial;
  ahSkeletonDark: THREE.MeshStandardMaterial;
  ahSoftTpuShell: THREE.MeshPhysicalMaterial;
  ahFingertipPad: THREE.MeshPhysicalMaterial;
  ahServoMicro: THREE.MeshStandardMaterial;
  ahServoHornWhite: THREE.MeshStandardMaterial;
  cameraBarrel: THREE.MeshStandardMaterial;
  cameraLensGlass: THREE.MeshPhysicalMaterial;
  wristLedEmissive: THREE.MeshStandardMaterial;
  dispose: () => void;
}

function createCanvas(width: number, height: number): HTMLCanvasElement | null {
  if (typeof document === 'undefined') return null;
  const c = document.createElement('canvas');
  c.width = width;
  c.height = height;
  return c;
}

/** Deterministic PRNG for repeatable procedural surface micro-detail */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Convert a 2D grayscale heightfield [0..1] into a tangent-space normal map CanvasTexture */
function heightfieldToNormalTexture(
  height: Float32Array,
  w: number,
  h: number,
  strength: number,
  repeatX = 1,
  repeatY = 1,
): THREE.CanvasTexture | null {
  const canvas = createCanvas(w, h);
  if (!canvas) return null;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  const img = ctx.createImageData(w, h);
  const data = img.data;

  const sample = (x: number, y: number): number => {
    const ix = ((x % w) + w) % w;
    const iy = ((y % h) + h) % h;
    return height[iy * w + ix];
  };

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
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
      const dz = 1.0;
      const invLen = 1.0 / Math.sqrt(dx * dx + dy * dy + dz * dz);

      const idx = (y * w + x) * 4;
      data[idx] = Math.round((-dx * invLen * 0.5 + 0.5) * 255);
      data[idx + 1] = Math.round((-dy * invLen * 0.5 + 0.5) * 255);
      data[idx + 2] = Math.round((dz * invLen * 0.5 + 0.5) * 255);
      data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.anisotropy = 4;
  return tex;
}

/** Generate FDM 3D-printed PLA/PETG layer-line diffuse, roughness, and normal maps */
function createFdmLayerTextures(
  baseHex: [number, number, number],
  seed: number,
  layerFreq: number,
  repeat = 6,
): {
  map: THREE.CanvasTexture | null;
  roughnessMap: THREE.CanvasTexture | null;
  normalMap: THREE.CanvasTexture | null;
} {
  const w = 256;
  const h = 256;
  const rng = mulberry32(seed);
  const height = new Float32Array(w * h);

  const diffCanvas = createCanvas(w, h);
  const roughCanvas = createCanvas(w, h);
  if (!diffCanvas || !roughCanvas) {
    return { map: null, roughnessMap: null, normalMap: null };
  }
  const dCtx = diffCanvas.getContext('2d')!;
  const rCtx = roughCanvas.getContext('2d')!;
  const dImg = dCtx.createImageData(w, h);
  const rImg = rCtx.createImageData(w, h);

  // Per-layer subtle extrusion variation (authentic 0.2mm FDM print lines)
  const rowBias = new Float32Array(h);
  for (let y = 0; y < h; y++) {
    rowBias[y] = (rng() - 0.5) * 0.16;
  }

  for (let y = 0; y < h; y++) {
    const phase = (y / h) * Math.PI * 2 * layerFreq;
    const ridge = Math.pow(0.5 + 0.5 * Math.sin(phase), 0.72);
    const bias = rowBias[y];
    for (let x = 0; x < w; x++) {
      const wobble = 0.08 * Math.sin((x / w) * Math.PI * 8 + y * 0.21);
      const microGrain = (rng() - 0.5) * 0.09;
      const hv = Math.max(0, Math.min(1, ridge * 0.8 + bias + wobble + microGrain));
      height[y * w + x] = hv;

      const idx = (y * w + x) * 4;
      const shade = 0.88 + hv * 0.22;
      dImg.data[idx] = Math.min(255, Math.max(0, Math.round(baseHex[0] * shade)));
      dImg.data[idx + 1] = Math.min(255, Math.max(0, Math.round(baseHex[1] * shade)));
      dImg.data[idx + 2] = Math.min(255, Math.max(0, Math.round(baseHex[2] * shade)));
      dImg.data[idx + 3] = 255;

      // Grooves between FDM layers are slightly rougher; bead crowns catch satin sheen
      const roughVal = Math.round((0.64 - hv * 0.20 + microGrain * 0.15) * 255);
      const rc = Math.min(255, Math.max(40, roughVal));
      rImg.data[idx] = rc;
      rImg.data[idx + 1] = rc;
      rImg.data[idx + 2] = rc;
      rImg.data[idx + 3] = 255;
    }
  }
  dCtx.putImageData(dImg, 0, 0);
  rCtx.putImageData(rImg, 0, 0);

  const map = new THREE.CanvasTexture(diffCanvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(repeat, repeat);
  map.anisotropy = 4;

  const roughnessMap = new THREE.CanvasTexture(roughCanvas);
  roughnessMap.wrapS = THREE.RepeatWrapping;
  roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(repeat, repeat);
  roughnessMap.anisotropy = 4;

  const normalMap = heightfieldToNormalTexture(height, w, h, 1.35, repeat, repeat);
  return { map, roughnessMap, normalMap };
}

/** Generate SO-101 recessed waffle/screw-grid texture for base plate & bracket fallbacks */
function createScrewGridTextures(): {
  map: THREE.CanvasTexture | null;
  normalMap: THREE.CanvasTexture | null;
} {
  const w = 256;
  const h = 256;
  const height = new Float32Array(w * h);
  const canvas = createCanvas(w, h);
  if (!canvas) return { map: null, normalMap: null };
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(w, h);

  const cells = 8;
  const cellPx = w / cells;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const fx = (x % cellPx) / cellPx;
      const fy = (y % cellPx) / cellPx;
      const inHole = fx > 0.22 && fx < 0.78 && fy > 0.22 && fy < 0.78;
      const bevelX = Math.min(Math.abs(fx - 0.22), Math.abs(fx - 0.78));
      const bevelY = Math.min(Math.abs(fy - 0.22), Math.abs(fy - 0.78));
      let hv = 0.88 + 0.08 * Math.sin(y * 0.9);
      if (inHole) {
        const edge = Math.min(bevelX, bevelY);
        hv = edge < 0.06 ? 0.35 + (edge / 0.06) * 0.15 : 0.12;
      }
      height[y * w + x] = hv;

      const idx = (y * w + x) * 4;
      const c = Math.round(14 + hv * 28);
      img.data[idx] = c;
      img.data[idx + 1] = c + 1;
      img.data[idx + 2] = c + 3;
      img.data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);

  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(2, 2);
  const normalMap = heightfieldToNormalTexture(height, w, h, 2.8, 2, 2);
  return { map, normalMap };
}

/** Generate compliant matte-teal soft TPU fine shore-85A micro-pebble grip textures */
function createSoftTpuTextures(
  baseRgb: [number, number, number],
  seed: number,
  ribbed = false,
): {
  map: THREE.CanvasTexture | null;
  roughnessMap: THREE.CanvasTexture | null;
  normalMap: THREE.CanvasTexture | null;
} {
  const w = 512;
  const h = 512;
  const rng = mulberry32(seed);
  const height = new Float32Array(w * h);

  const dCanvas = createCanvas(w, h);
  const rCanvas = createCanvas(w, h);
  if (!dCanvas || !rCanvas) return { map: null, roughnessMap: null, normalMap: null };
  const dCtx = dCanvas.getContext('2d')!;
  const rCtx = rCanvas.getContext('2d')!;
  const dImg = dCtx.createImageData(w, h);
  const rImg = rCtx.createImageData(w, h);

  // Fine multi-frequency tactile shore-85A micro-pebble heightfield
  const gridN = 128;
  const mask = gridN - 1;
  const coarse = new Float32Array(gridN * gridN);
  for (let i = 0; i < coarse.length; i++) coarse[i] = rng();

  const bilerp = (u: number, v: number): number => {
    const gx = u * gridN;
    const gy = v * gridN;
    const x0 = Math.floor(gx) & mask;
    const y0 = Math.floor(gy) & mask;
    const x1 = (x0 + 1) & mask;
    const y1 = (y0 + 1) & mask;
    const tx = gx - Math.floor(gx);
    const ty = gy - Math.floor(gy);
    const a = coarse[y0 * gridN + x0] * (1 - tx) + coarse[y0 * gridN + x1] * tx;
    const b = coarse[y1 * gridN + x0] * (1 - tx) + coarse[y1 * gridN + x1] * tx;
    return a * (1 - ty) + b * ty;
  };

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const u = x / w;
      const v = y / h;
      const pebble = bilerp(u, v) * 0.62 + (rng() - 0.5) * 0.11;
      const rib = ribbed ? 0.34 * (0.5 + 0.5 * Math.sin(v * Math.PI * 2 * 32)) : 0;
      const layer = 0.055 * Math.sin(v * Math.PI * 2 * 72);
      const hv = Math.max(0, Math.min(1, pebble * 0.74 + rib + layer));
      height[y * w + x] = hv;

      const idx = (y * w + x) * 4;
      const shade = 0.92 + hv * 0.15;
      dImg.data[idx] = Math.min(255, Math.round(baseRgb[0] * shade));
      dImg.data[idx + 1] = Math.min(255, Math.round(baseRgb[1] * shade));
      dImg.data[idx + 2] = Math.min(255, Math.round(baseRgb[2] * shade));
      dImg.data[idx + 3] = 255;

      const rv = Math.round((0.74 - hv * 0.14) * 255);
      rImg.data[idx] = rv;
      rImg.data[idx + 1] = rv;
      rImg.data[idx + 2] = rv;
      rImg.data[idx + 3] = 255;
    }
  }
  dCtx.putImageData(dImg, 0, 0);
  rCtx.putImageData(rImg, 0, 0);

  const repeat = ribbed ? 3 : 6;
  const map = new THREE.CanvasTexture(dCanvas);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(repeat, repeat);
  map.anisotropy = 4;

  const roughnessMap = new THREE.CanvasTexture(rCanvas);
  roughnessMap.wrapS = THREE.RepeatWrapping;
  roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(repeat, repeat);
  roughnessMap.anisotropy = 4;

  const normalMap = heightfieldToNormalTexture(height, w, h, ribbed ? 2.0 : 1.05, repeat, repeat);
  return { map, roughnessMap, normalMap };
}

/**
 * Procedural Canvas Decal matching the real "LeRobot" cartoon mascot sticker
 * visible on the upper arm link in the user's SO-101 photo!
 */
export function createLeRobotStickerTexture(): THREE.CanvasTexture | null {
  const w = 1024;
  const h = 320;
  const canvas = createCanvas(w, h);
  if (!canvas) return null;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;

  ctx.clearRect(0, 0, w, h);

  // Outer die-cut white vinyl sticker pill silhouette
  ctx.save();
  ctx.fillStyle = '#f6f7f9';
  ctx.shadowColor = 'rgba(0,0,0,0.35)';
  ctx.shadowBlur = 10;
  ctx.shadowOffsetY = 3;

  // Draw rounded die-cut pill shape hugging circle emblem + "LeRobot" wordmark
  ctx.beginPath();
  ctx.arc(172, 160, 128, 0, Math.PI * 2);
  ctx.roundRect(172, 52, 816, 216, 62);
  ctx.fill();
  ctx.restore();

  // Subtle glossy white sticker border highlight
  ctx.strokeStyle = '#dde2e8';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.roundRect(46, 54, 940, 212, 60);
  ctx.stroke();

  // Left circular HuggingFace/LeRobot orange-gold mascot badge
  const cx = 172;
  const cy = 160;
  const rOuter = 104;

  // Outer dark charcoal outline ring
  ctx.fillStyle = '#252930';
  ctx.beginPath();
  ctx.arc(cx, cy, rOuter, 0, Math.PI * 2);
  ctx.fill();

  // Warm orange-gold radial badge interior (matches photo's orange/yellow mascot badge)
  const grad = ctx.createRadialGradient(cx - 24, cy - 26, 12, cx, cy, rOuter - 6);
  grad.addColorStop(0, '#ffd43b');
  grad.addColorStop(0.55, '#f59f00');
  grad.addColorStop(1, '#e8590c');
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(cx, cy, rOuter - 7, 0, Math.PI * 2);
  ctx.fill();

  // Inner concentric bright yellow ring motif (mechanical wheel / flower emblem)
  ctx.strokeStyle = '#fff3bf';
  ctx.lineWidth = 8;
  ctx.beginPath();
  ctx.arc(cx - 10, cy - 8, 56, 0, Math.PI * 2);
  ctx.stroke();

  // Little daisy/gear flower accent inside upper-left of orange circle
  ctx.fillStyle = '#fff9db';
  for (let i = 0; i < 6; i++) {
    const a = (i / 6) * Math.PI * 2;
    ctx.beginPath();
    ctx.arc(cx - 14 + Math.cos(a) * 20, cy - 12 + Math.sin(a) * 20, 11, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.fillStyle = '#f08c00';
  ctx.beginPath();
  ctx.arc(cx - 14, cy - 12, 11, 0, Math.PI * 2);
  ctx.fill();

  // Cute white cartoon robot/mascot head peeking bottom-right inside badge
  const rx = cx + 32;
  const ry = cy + 36;
  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = '#1e2229';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.roundRect(rx - 34, ry - 30, 68, 56, 18);
  ctx.fill();
  ctx.stroke();

  // Cute dark visor/face inside robot head
  ctx.fillStyle = '#1e2229';
  ctx.beginPath();
  ctx.roundRect(rx - 22, ry - 16, 44, 24, 9);
  ctx.fill();

  // Bright expressive eyes
  ctx.fillStyle = '#ffffff';
  ctx.beginPath();
  ctx.arc(rx - 9, ry - 4, 5.5, 0, Math.PI * 2);
  ctx.arc(rx + 9, ry - 4, 5.5, 0, Math.PI * 2);
  ctx.fill();

  // Little smile
  ctx.strokeStyle = '#1e2229';
  ctx.lineWidth = 4;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.arc(rx, ry + 11, 8, 0.15 * Math.PI, 0.85 * Math.PI);
  ctx.stroke();

  // Bold dark charcoal "LeRobot" lettering matching Photo 1 typography
  ctx.fillStyle = '#20242c';
  ctx.font = '900 162px "Inter", "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif';
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';
  ctx.fillText('LeRobot', 310, 168);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/** Procedural Waveshare servo bus controller PCB texture (back of SO-101 base) */
function createWavesharePcbTexture(): THREE.CanvasTexture | null {
  const w = 256;
  const h = 256;
  const canvas = createCanvas(w, h);
  if (!canvas) return null;
  const ctx = canvas.getContext('2d')!;

  // Matte dark green-black solder mask
  ctx.fillStyle = '#142d22';
  ctx.fillRect(0, 0, w, h);

  // Subtle copper traces
  ctx.strokeStyle = '#1e4635';
  ctx.lineWidth = 3;
  for (let i = 0; i < 14; i++) {
    ctx.beginPath();
    ctx.moveTo(20 + i * 16, 20);
    ctx.lineTo(20 + i * 16, 110);
    ctx.lineTo(40 + i * 14, 150);
    ctx.lineTo(40 + i * 14, 236);
    ctx.stroke();
  }

  // Gold solder pads & mounting rings
  ctx.fillStyle = '#d4af37';
  const corners = [
    [22, 22],
    [w - 22, 22],
    [22, h - 22],
    [w - 22, h - 22],
  ];
  for (const [x, y] of corners) {
    ctx.beginPath();
    ctx.arc(x, y, 12, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#111';
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#d4af37';
  }

  // Central black IC chip
  ctx.fillStyle = '#15171a';
  ctx.fillRect(92, 92, 72, 72);
  ctx.strokeStyle = '#8b939e';
  ctx.lineWidth = 2;
  for (let i = 0; i < 6; i++) {
    ctx.beginPath();
    ctx.moveTo(98 + i * 11, 86);
    ctx.lineTo(98 + i * 11, 92);
    ctx.moveTo(98 + i * 11, 164);
    ctx.lineTo(98 + i * 11, 170);
    ctx.stroke();
  }

  // Silkscreen markings
  ctx.fillStyle = '#d8e0dc';
  ctx.font = 'bold 14px monospace';
  ctx.fillText('BUS SERVO', 78, 42);
  ctx.fillText('STS3215 12V', 72, 222);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createRobotMaterialLibrary(): RobotMaterialLibrary {
  const disposableTextures: THREE.Texture[] = [];
  const disposableMaterials: THREE.Material[] = [];

  const trackTex = <T extends THREE.Texture | null>(t: T): T => {
    if (t) disposableTextures.push(t);
    return t;
  };
  const trackMat = <T extends THREE.Material>(m: T): T => {
    disposableMaterials.push(m);
    return m;
  };

  // 1. Matte black FDM 3D-printed PLA/PETG for SO-101 structure (calibrated for bright outdoor sunlight!)
  const fdmBlack = createFdmLayerTextures([34, 37, 42], 101, 68, 6);
  trackTex(fdmBlack.map);
  trackTex(fdmBlack.roughnessMap);
  trackTex(fdmBlack.normalMap);

  const so101BlackPLA = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: fdmBlack.map,
      roughnessMap: fdmBlack.roughnessMap,
      normalMap: fdmBlack.normalMap,
      normalScale: new THREE.Vector2(0.5, 0.5),
      roughness: 0.68,
      metalness: 0.05,
      envMapIntensity: 0.72,
    }),
  );

  // 2. Recessed screw-grid texture for procedural fallback base/brackets
  const gridTex = createScrewGridTextures();
  trackTex(gridTex.map);
  trackTex(gridTex.normalMap);
  const so101GridBracket = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: gridTex.map,
      normalMap: gridTex.normalMap,
      normalScale: new THREE.Vector2(0.85, 0.85),
      roughness: 0.58,
      metalness: 0.07,
      envMapIntensity: 0.72,
    }),
  );

  // 3. Feetech STS3215 dark satin ABS servo body
  const servoHousingDark = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x191c22,
      roughness: 0.38,
      metalness: 0.14,
      envMapIntensity: 0.75,
    }),
  );

  // 4. Anodized dark aluminum servo horn / spline
  const servoHornMetal = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x2e333c,
      roughness: 0.30,
      metalness: 0.78,
      envMapIntensity: 0.85,
    }),
  );

  // 5. Brushed stainless steel M2.5 horn & adapter bolts (crisp specular without white blowout)
  const stainlessBolt = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xd0d6de,
      roughness: 0.28,
      metalness: 0.88,
      envMapIntensity: 0.85,
    }),
  );

  // 6. Brass ball-joints / servo gear splines
  const brassAccent = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xcfa449,
      roughness: 0.28,
      metalness: 0.85,
      envMapIntensity: 0.85,
    }),
  );

  // 7. LeRobot cartoon mascot decal sticker
  const stickerTex = trackTex(createLeRobotStickerTexture());
  const lerobotSticker = trackMat(
    new THREE.MeshStandardMaterial({
      map: stickerTex,
      transparent: true,
      alphaTest: 0.15,
      roughness: 0.38,
      metalness: 0.02,
      envMapIntensity: 0.65,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    }),
  );

  // 8. Waveshare Bus PCB + connectors
  const pcbTex = trackTex(createWavesharePcbTexture());
  const pcbBoard = trackMat(
    new THREE.MeshStandardMaterial({
      map: pcbTex,
      roughness: 0.42,
      metalness: 0.18,
    }),
  );
  const jstWhitePlastic = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xe9ecef,
      roughness: 0.45,
      metalness: 0.02,
    }),
  );
  const pinHeaderYellow = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xf1c40f,
      roughness: 0.38,
      metalness: 0.08,
    }),
  );

  // 9. Red-White-Black 3-conductor Feetech servo wiring harness (Photo 1 & 2 signature look!)
  const wireRed = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xc92a2a,
      roughness: 0.34,
      metalness: 0.04,
    }),
  );
  const wireWhite = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xebedf0,
      roughness: 0.36,
      metalness: 0.02,
    }),
  );
  const wireBlack = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x15171b,
      roughness: 0.4,
      metalness: 0.04,
    }),
  );

  // 10. Pollen Robotics Amazing Hand — Two-Material Build:
  //     (a) Rigid matte dark-grey/black 3D-printed inner skeleton ("bones" + hand plate + frames)
  const fdmSkeleton = createFdmLayerTextures([44, 48, 54], 202, 54, 4);
  trackTex(fdmSkeleton.map);
  trackTex(fdmSkeleton.roughnessMap);
  trackTex(fdmSkeleton.normalMap);

  const ahSkeletonDark = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: fdmSkeleton.map,
      roughnessMap: fdmSkeleton.roughnessMap,
      normalMap: fdmSkeleton.normalMap,
      normalScale: new THREE.Vector2(0.35, 0.35),
      roughness: 0.66,
      metalness: 0.08,
    }),
  );

  //     (b) Soft compliant matte-teal TPU outer finger shells & palm cover (tactile shore-85A silicone micro-sheen)
  const softTpu = createSoftTpuTextures([38, 108, 112], 303, false);
  trackTex(softTpu.map);
  trackTex(softTpu.roughnessMap);
  trackTex(softTpu.normalMap);

  const ahSoftTpuShell = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      map: softTpu.map,
      roughnessMap: softTpu.roughnessMap,
      normalMap: softTpu.normalMap,
      normalScale: new THREE.Vector2(0.58, 0.58),
      roughness: 0.62,
      metalness: 0.0,
      sheen: 0.46,
      sheenRoughness: 0.48,
      sheenColor: new THREE.Color(0x9ce2df),
      clearcoat: 0.14,
      clearcoatRoughness: 0.48,
      envMapIntensity: 0.68,
    }),
  );

  //     (c) Soft high-friction charcoal ribbed TPU fingertip pads
  const tipPad = createSoftTpuTextures([40, 46, 50], 404, true);
  trackTex(tipPad.map);
  trackTex(tipPad.roughnessMap);
  trackTex(tipPad.normalMap);

  const ahFingertipPad = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      map: tipPad.map,
      roughnessMap: tipPad.roughnessMap,
      normalMap: tipPad.normalMap,
      normalScale: new THREE.Vector2(0.68, 0.68),
      roughness: 0.78,
      metalness: 0.0,
      sheen: 0.25,
      sheenRoughness: 0.72,
      sheenColor: new THREE.Color(0x6c757d),
      envMapIntensity: 0.55,
    }),
  );

  const ahServoMicro = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x222831,
      roughness: 0.38,
      metalness: 0.16,
    }),
  );

  const ahServoHornWhite = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0xe6e9ed,
      roughness: 0.42,
      metalness: 0.02,
    }),
  );

  // 11. Sleek Machine-Vision Wrist Camera & Recessed Smoked-Diffuser LED Bezel
  const cameraBarrel = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x1e232a,
      roughness: 0.34,
      metalness: 0.72,
      envMapIntensity: 0.85,
    }),
  );

  const cameraLensGlass = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0x091324,
      roughness: 0.04,
      metalness: 0.12,
      clearcoat: 1.0,
      clearcoatRoughness: 0.03,
      iridescence: 0.72,
      iridescenceIOR: 1.46,
      reflectivity: 0.95,
    }),
  );

  const wristLedEmissive = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x3b4048,
      emissive: new THREE.Color(0xfff1d6),
      emissiveIntensity: 0.0,
      roughness: 0.36,
      metalness: 0.08,
    }),
  );

  return {
    so101BlackPLA,
    so101GridBracket,
    servoHousingDark,
    servoHornMetal,
    stainlessBolt,
    brassAccent,
    lerobotSticker,
    pcbBoard,
    jstWhitePlastic,
    pinHeaderYellow,
    wireRed,
    wireWhite,
    wireBlack,
    ahSkeletonDark,
    ahSoftTpuShell,
    ahFingertipPad,
    ahServoMicro,
    ahServoHornWhite,
    cameraBarrel,
    cameraLensGlass,
    wristLedEmissive,
    dispose: () => {
      for (const tex of disposableTextures) tex.dispose();
      for (const mat of disposableMaterials) mat.dispose();
    },
  };
}
