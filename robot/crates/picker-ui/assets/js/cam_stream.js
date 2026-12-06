// Ultra-Low-Latency Multi-Camera Grid (/ws/cam/{name} binary PKJF frames).
// Uses off-main-thread createImageBitmap(blob) with a 1-slot in-flight latch
// (busy + pendingFrame) so stale frames are dropped immediately and latency never drifts.

import { apiPostJson, showToast, wsUrl } from "/ui/telemetry_ws.js";

const CAM_MAGIC_0 = 0x50; // 'P'
const CAM_MAGIC_1 = 0x4b; // 'K'
const CAM_MAGIC_2 = 0x4a; // 'J'
const CAM_MAGIC_3 = 0x46; // 'F'
const HEADER_LEN = 24;

export function parsePkJfFrame(buffer) {
  if (!(buffer instanceof ArrayBuffer) || buffer.byteLength <= HEADER_LEN) {
    return null;
  }
  const dv = new DataView(buffer);
  if (
    dv.getUint8(0) !== CAM_MAGIC_0 ||
    dv.getUint8(1) !== CAM_MAGIC_1 ||
    dv.getUint8(2) !== CAM_MAGIC_2 ||
    dv.getUint8(3) !== CAM_MAGIC_3
  ) {
    return null;
  }
  const seq = dv.getUint32(4, true);
  // Safe u64 LE read up to 2^53 without requiring BigInt conversion overhead
  const tsLo = dv.getUint32(8, true);
  const tsHi = dv.getUint32(12, true);
  const captureTsUs = tsLo + tsHi * 4294967296;
  const width = dv.getUint16(16, true);
  const height = dv.getUint16(18, true);
  const wireMs = dv.getUint16(20, true);
  const fpsX10 = dv.getUint16(22, true);
  const jpegView = new Uint8Array(buffer, HEADER_LEN);

  return {
    seq,
    captureTsUs,
    width,
    height,
    wireMs,
    camFps: fpsX10 / 10,
    jpegBytes: jpegView,
    byteLength: jpegView.byteLength,
    receivedAtMs: performance.now(),
  };
}

function sanitizeRotationDeg(deg) {
  return deg === 90 || deg === 180 || deg === 270 ? deg : 0;
}

class CameraStreamCard {
  constructor(camInfo, { onFpsSample, onControlSynced } = {}) {
    this.name = camInfo.name;
    this.info = camInfo;
    this.onFpsSample = onFpsSample;
    this.onControlSynced = onControlSynced;
    this.rotation = sanitizeRotationDeg(camInfo.rotationDeg);
    this.rotationSyncUntilMs = 0;
    this.flashOn = false;

    // 1-slot zero-backlog decode latch
    this.busy = false;
    this.pendingFrame = null;
    this.lastFrame = null;
    this.lastFrameAtMs = 0;
    this.clientDropped = 0;

    // Rolling client render FPS counter
    this.renderCount = 0;
    this.fpsWindowStart = performance.now();
    this.clientFps = 0;

    this.ws = null;
    this.backoffMs = 250;
    this.reconnectTimer = null;
    this.disposed = false;

    this.root = this.buildDom(camInfo);
    this.ctx = this.canvas.getContext("2d", { alpha: false, desynchronized: true });
    this.applyRotationUi();
    this.connect();
  }

  buildDom(info) {
    const card = document.createElement("article");
    card.className = "cam-card";
    card.dataset.camName = info.name;

    // Top bar: identity + toolbar
    const bar = document.createElement("div");
    bar.className = "cam-card-bar";

    const idGroup = document.createElement("div");
    idGroup.className = "cam-id-group";

    this.elLed = document.createElement("span");
    this.elLed.className = "panel-dot dot-warn";

    this.elName = document.createElement("span");
    this.elName.className = "cam-name mono";
    this.elName.textContent = info.name;

    this.elTransport = document.createElement("span");
    this.elTransport.className = "pill pill-neutral mono";
    this.elTransport.textContent = info.transport;

    idGroup.append(this.elLed, this.elName, this.elTransport);

    const tools = document.createElement("div");
    tools.className = "cam-tools";

    const rotGroup = document.createElement("div");
    rotGroup.className = "cam-rot-group";
    rotGroup.title = "Synced to server & LLM harness";

    this.elBtnRotCcw = document.createElement("button");
    this.elBtnRotCcw.type = "button";
    this.elBtnRotCcw.className = "btn btn-ghost btn-xs mono";
    this.elBtnRotCcw.textContent = "↺ -90°";
    this.elBtnRotCcw.title = "Rotate -90° (Synced to server & LLM harness)";
    this.elBtnRotCcw.addEventListener("click", () => {
      this.requestRotation((this.rotation + 270) % 360);
    });

    this.elRotBadge = document.createElement("button");
    this.elRotBadge.type = "button";
    this.elRotBadge.className = "cam-rot-badge mono";
    this.elRotBadge.title = "Canonical orientation (click to reset to 0°; Synced to server & LLM harness)";
    this.elRotBadge.addEventListener("click", () => {
      this.requestRotation(this.rotation === 0 ? 90 : 0);
    });

    this.elBtnRotCw = document.createElement("button");
    this.elBtnRotCw.type = "button";
    this.elBtnRotCw.className = "btn btn-ghost btn-xs mono";
    this.elBtnRotCw.textContent = "↻ +90°";
    this.elBtnRotCw.title = "Rotate +90° (Synced to server & LLM harness)";
    this.elBtnRotCw.addEventListener("click", () => {
      this.requestRotation((this.rotation + 90) % 360);
    });

    rotGroup.append(this.elBtnRotCcw, this.elRotBadge, this.elBtnRotCw);

    const btnSnap = document.createElement("button");
    btnSnap.type = "button";
    btnSnap.className = "btn btn-ghost btn-xs";
    btnSnap.textContent = "Snap";
    btnSnap.title = "Download oriented snapshot";
    btnSnap.addEventListener("click", () => this.downloadSnapshot());

    const btnFs = document.createElement("button");
    btnFs.type = "button";
    btnFs.className = "btn btn-ghost btn-xs";
    btnFs.textContent = "Full";
    btnFs.title = "Toggle fullscreen feed";
    btnFs.addEventListener("click", () => this.toggleFullscreen());

    tools.append(rotGroup, btnSnap, btnFs);
    bar.append(idGroup, tools);
    card.appendChild(bar);

    // Optional live OV2640 controls bar
    this.elCtrlBar = document.createElement("div");
    this.elCtrlBar.className = info.controllable ? "cam-ov2640-bar" : "cam-ov2640-bar hidden";

    const resWrap = document.createElement("label");
    resWrap.className = "inline-field";
    const resLbl = document.createElement("span");
    resLbl.className = "field-label";
    resLbl.textContent = "RES";
    this.elResSelect = document.createElement("select");
    this.elResSelect.className = "ctrl-select ctrl-select-xs mono";
    for (const [val, label] of [
      ["QVGA", "QVGA 320×240"],
      ["VGA", "VGA 640×480"],
      ["SVGA", "SVGA 800×600"],
    ]) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      if (val === "VGA") opt.selected = true;
      this.elResSelect.appendChild(opt);
    }
    this.elResSelect.addEventListener("change", () => {
      this.sendCameraControl({ res: this.elResSelect.value });
    });
    resWrap.append(resLbl, this.elResSelect);

    const qualWrap = document.createElement("label");
    qualWrap.className = "inline-field";
    const qualLbl = document.createElement("span");
    qualLbl.className = "field-label";
    qualLbl.textContent = "QUAL";
    this.elQualSelect = document.createElement("select");
    this.elQualSelect.className = "ctrl-select ctrl-select-xs mono";
    for (const [val, label] of [
      [8, "8 (Sharp)"],
      [12, "12 (Balanced)"],
      [18, "18 (Fast)"],
      [26, "26 (Turbo)"],
    ]) {
      const opt = document.createElement("option");
      opt.value = String(val);
      opt.textContent = label;
      if (val === 12) opt.selected = true;
      this.elQualSelect.appendChild(opt);
    }
    this.elQualSelect.addEventListener("change", () => {
      this.sendCameraControl({ qual: Number.parseInt(this.elQualSelect.value, 10) });
    });
    qualWrap.append(qualLbl, this.elQualSelect);

    this.elBtnFlash = document.createElement("button");
    this.elBtnFlash.type = "button";
    this.elBtnFlash.className = "btn btn-ghost btn-xs mono";
    this.elBtnFlash.textContent = "FLASH: OFF";
    this.elBtnFlash.addEventListener("click", () => {
      this.flashOn = !this.flashOn;
      this.elBtnFlash.textContent = this.flashOn ? "FLASH: ON" : "FLASH: OFF";
      this.elBtnFlash.className = this.flashOn
        ? "btn btn-warn btn-xs mono"
        : "btn btn-ghost btn-xs mono";
      this.sendCameraControl({ flash: this.flashOn });
    });

    this.elCtrlBar.append(resWrap, qualWrap, this.elBtnFlash);
    card.appendChild(this.elCtrlBar);

    // Canvas viewport + translucent HUD overlay
    const stage = document.createElement("div");
    stage.className = "cam-stage";

    this.canvas = document.createElement("canvas");
    this.canvas.className = "cam-canvas";
    this.canvas.width = info.width || 640;
    this.canvas.height = info.height || 480;

    const hudTop = document.createElement("div");
    hudTop.className = "cam-hud-top mono";
    this.elHudRes = document.createElement("span");
    this.elHudRes.className = "cam-hud-chip";
    this.elHudRes.textContent = `${info.width || "--"}×${info.height || "--"}`;
    this.elHudSeq = document.createElement("span");
    this.elHudSeq.className = "cam-hud-chip";
    this.elHudSeq.textContent = "WS CONNECTING";
    hudTop.append(this.elHudRes, this.elHudSeq);

    const hudBottom = document.createElement("div");
    hudBottom.className = "cam-hud-bottom mono";
    this.hudUiFps = this.makeHudMetric(hudBottom, "UI", "-- fps");
    this.hudCamFps = this.makeHudMetric(hudBottom, "CAM", "-- fps");
    this.hudKb = this.makeHudMetric(hudBottom, "JPEG", "-- KB");
    this.hudWire = this.makeHudMetric(hudBottom, "WIRE", "-- ms");
    this.hudDec = this.makeHudMetric(hudBottom, "DEC", "-- ms");
    this.hudAge = this.makeHudMetric(hudBottom, "AGE", "-- ms");

    this.elOverlayMsg = document.createElement("div");
    this.elOverlayMsg.className = "cam-overlay-msg mono";
    this.elOverlayMsg.textContent = `STREAMING /ws/cam/${info.name}...`;

    stage.append(this.canvas, hudTop, hudBottom, this.elOverlayMsg);
    card.appendChild(stage);
    return card;
  }

  makeHudMetric(parent, key, initial) {
    const wrap = document.createElement("span");
    wrap.className = "cam-hud-metric";
    const k = document.createElement("span");
    k.className = "cam-hud-k";
    k.textContent = key;
    const v = document.createElement("span");
    v.className = "cam-hud-v";
    v.textContent = initial;
    wrap.append(k, v);
    parent.appendChild(wrap);
    return v;
  }

  applyRotationLocal(deg) {
    const clean = sanitizeRotationDeg(deg);
    const changed = this.rotation !== clean;
    this.rotation = clean;
    this.applyRotationUi();
    // Re-render last frame immediately if cached
    if (changed && this.lastFrame && !this.busy) {
      this.decodeAndRender(this.lastFrame);
    }
  }

  async requestRotation(deg) {
    const next = sanitizeRotationDeg(deg);
    const prev = this.rotation;
    // Optimistic UI update while POST /cameras/{name}/control syncs to server + LLM
    this.rotationSyncUntilMs = performance.now() + 1500;
    this.applyRotationLocal(next);

    const url = `/cameras/${encodeURIComponent(this.name)}/control`;
    try {
      const res = await apiPostJson(url, { rotation_deg: next });
      if (res.ok) {
        const confirmed = sanitizeRotationDeg(res.data?.rotation_deg ?? next);
        this.info = { ...this.info, rotationDeg: confirmed };
        this.rotationSyncUntilMs = 0;
        this.applyRotationLocal(confirmed);
        if (this.onControlSynced) this.onControlSynced();
        showToast(`${this.name}: rotation ${confirmed}° (synced to server & LLM)`, "ok", 2200);
      } else {
        this.rotationSyncUntilMs = 0;
        this.applyRotationLocal(sanitizeRotationDeg(this.info?.rotationDeg ?? prev));
        const detail = res.data?.detail || `HTTP ${res.status}`;
        showToast(`${this.name} rotation failed: ${detail}`, "warn", 3000);
      }
    } catch (err) {
      this.rotationSyncUntilMs = 0;
      this.applyRotationLocal(sanitizeRotationDeg(this.info?.rotationDeg ?? prev));
      showToast(`${this.name} rotation error: ${err.message}`, "danger", 3000);
    }
  }

  applyRotationUi() {
    this.elRotBadge.textContent = `${this.rotation}°`;
    this.elRotBadge.className =
      this.rotation !== 0 ? "cam-rot-badge mono rotated" : "cam-rot-badge mono";
  }

  async sendCameraControl(payload) {
    const url = `/cameras/${encodeURIComponent(this.name)}/control`;
    try {
      const res = await apiPostJson(url, payload);
      if (res.ok) {
        const desc = Object.entries(payload)
          .map(([k, v]) => `${k}=${v}`)
          .join(" ");
        showToast(`${this.name}: ${desc}`, "ok", 2200);
      } else {
        const detail = res.data?.detail || `HTTP ${res.status}`;
        showToast(`${this.name} control failed: ${detail}`, "warn", 3000);
      }
    } catch (err) {
      showToast(`${this.name} control error: ${err.message}`, "danger", 3000);
    }
  }

  downloadSnapshot() {
    const stamp = new Date().toISOString().replace(/[:.]/g, "-");
    const filename = `${this.name}_${stamp}.jpg`;
    if (this.rotation === 0 && this.lastFrame?.jpegBytes) {
      const blob = new Blob([this.lastFrame.jpegBytes], { type: "image/jpeg" });
      this.triggerDownload(blob, filename);
      showToast(`Saved ${filename}`, "ok", 2000);
      return;
    }
    this.canvas.toBlob(
      (blob) => {
        if (!blob) {
          showToast(`No frame ready on ${this.name}`, "warn", 2000);
          return;
        }
        this.triggerDownload(blob, filename);
        showToast(`Saved upright ${filename}`, "ok", 2000);
      },
      "image/jpeg",
      0.92
    );
  }

  triggerDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  toggleFullscreen() {
    if (document.fullscreenElement === this.root) {
      document.exitFullscreen().catch(() => {});
    } else {
      this.root.requestFullscreen().catch(() => {});
    }
  }

  updateStats(info) {
    this.info = info;
    this.elTransport.textContent = info.transport;
    this.elLed.className = info.connected ? "panel-dot dot-ok" : "panel-dot dot-danger";
    if (info.controllable) {
      this.elCtrlBar.classList.remove("hidden");
    } else {
      this.elCtrlBar.classList.add("hidden");
    }
    // Sync canonical rotation_deg from server telemetry (/ws/telemetry & /cameras)
    const serverRot = sanitizeRotationDeg(info.rotationDeg);
    if (serverRot === this.rotation) {
      this.rotationSyncUntilMs = 0;
    } else if (performance.now() >= this.rotationSyncUntilMs) {
      this.applyRotationLocal(serverRot);
    }
    // Fill cam FPS from telemetry if WS hasn't delivered a header yet
    if (this.lastFrameAtMs === 0 && typeof info.fps === "number") {
      this.hudCamFps.textContent = `${info.fps.toFixed(1)} fps`;
    }
  }

  connect() {
    if (this.disposed) return;
    this.clearReconnect();
    if (this.ws) {
      try {
        this.ws.onopen = null;
        this.ws.onmessage = null;
        this.ws.onerror = null;
        this.ws.onclose = null;
        this.ws.close();
      } catch {
        // ignore
      }
      this.ws = null;
    }

    const path = `/ws/cam/${encodeURIComponent(this.name)}`;
    let sock;
    try {
      sock = new WebSocket(wsUrl(path));
    } catch {
      this.scheduleReconnect();
      return;
    }
    sock.binaryType = "arraybuffer";
    this.ws = sock;

    sock.onopen = () => {
      if (this.disposed || this.ws !== sock) return;
      this.backoffMs = 250;
      this.elHudSeq.textContent = "WS LIVE";
    };

    sock.onmessage = (ev) => {
      if (this.disposed || this.ws !== sock) return;
      if (!(ev.data instanceof ArrayBuffer)) return;
      const frame = parsePkJfFrame(ev.data);
      if (!frame) return;

      // Non-naive 1-slot in-flight latch: drop superseded frames immediately!
      if (this.busy) {
        if (this.pendingFrame) this.clientDropped += 1;
        this.pendingFrame = frame;
        return;
      }
      this.decodeAndRender(frame);
    };

    sock.onerror = () => {
      // handled on close
    };

    sock.onclose = () => {
      if (this.disposed || this.ws !== sock) return;
      this.ws = null;
      this.elHudSeq.textContent = "WS RECONNECTING";
      this.scheduleReconnect();
    };
  }

  async decodeAndRender(initialFrame) {
    this.busy = true;
    try {
      let current = initialFrame;
      while (current && !this.disposed) {
        const t0 = performance.now();
        const blob = new Blob([current.jpegBytes], { type: "image/jpeg" });
        let bitmap = null;
        try {
          bitmap = await createImageBitmap(blob);
          const decodeMs = performance.now() - t0;
          if (!this.disposed) {
            this.drawBitmap(bitmap, current, decodeMs);
          }
        } catch {
          // Ignore malformed JPEG frame and keep draining newest pending frame
        } finally {
          if (bitmap) bitmap.close(); // Release GPU texture immediately
        }
        current = this.pendingFrame;
        this.pendingFrame = null;
      }
    } finally {
      this.busy = false;
      if (this.pendingFrame && !this.disposed) {
        const next = this.pendingFrame;
        this.pendingFrame = null;
        this.decodeAndRender(next);
      }
    }
  }

  drawBitmap(bitmap, frame, decodeMs) {
    const bw = bitmap.width;
    const bh = bitmap.height;
    const rotated = this.rotation === 90 || this.rotation === 270;
    const cw = rotated ? bh : bw;
    const ch = rotated ? bw : bh;

    if (this.canvas.width !== cw || this.canvas.height !== ch) {
      this.canvas.width = cw;
      this.canvas.height = ch;
    }

    if (this.rotation === 0) {
      this.ctx.drawImage(bitmap, 0, 0);
    } else {
      this.ctx.save();
      this.ctx.translate(cw / 2, ch / 2);
      this.ctx.rotate((this.rotation * Math.PI) / 180);
      this.ctx.drawImage(bitmap, -bw / 2, -bh / 2);
      this.ctx.restore();
    }

    this.lastFrame = frame;
    this.lastFrameAtMs = frame.receivedAtMs;
    this.elOverlayMsg.classList.add("hidden");

    // Rolling client render FPS
    this.renderCount += 1;
    const now = performance.now();
    const dt = now - this.fpsWindowStart;
    if (dt >= 500) {
      this.clientFps = (this.renderCount * 1000) / dt;
      this.renderCount = 0;
      this.fpsWindowStart = now;
      if (this.onFpsSample) this.onFpsSample();
    }

    const rawW = frame.width || bw;
    const rawH = frame.height || bh;
    const dispW = rotated ? rawH : rawW;
    const dispH = rotated ? rawW : rawH;
    this.elHudRes.textContent = `${dispW}×${dispH}${this.rotation ? ` ↻${this.rotation}°` : ""}`;
    this.elHudSeq.textContent = `#${frame.seq}`;
    this.hudUiFps.textContent = `${this.clientFps.toFixed(1)} fps`;
    this.hudCamFps.textContent = `${frame.camFps.toFixed(1)} fps`;
    this.hudKb.textContent = `${(frame.byteLength / 1024).toFixed(1)} KB`;
    this.hudWire.textContent = `${frame.wireMs} ms`;
    this.hudDec.textContent = `${decodeMs.toFixed(1)} ms`;
    this.hudAge.textContent = "0 ms";
    this.hudAge.className = "cam-hud-v";
  }

  refreshAge(nowMs) {
    if (this.lastFrameAtMs <= 0) return;
    const ageMs = Math.max(0, Math.round(nowMs - this.lastFrameAtMs));
    this.hudAge.textContent = `${ageMs} ms`;
    if (ageMs > 2000) {
      this.hudAge.className = "cam-hud-v danger";
      this.clientFps = 0;
      this.hudUiFps.textContent = "0.0 fps";
    } else if (ageMs > 500) {
      this.hudAge.className = "cam-hud-v warn";
    } else {
      this.hudAge.className = "cam-hud-v";
    }
  }

  scheduleReconnect() {
    if (this.disposed) return;
    this.clearReconnect();
    const delay = this.backoffMs + Math.floor(Math.random() * 120);
    this.backoffMs = Math.min(this.backoffMs * 2, 2500);
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  clearReconnect() {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  dispose() {
    this.disposed = true;
    this.pendingFrame = null;
    this.lastFrame = null;
    this.clearReconnect();
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // ignore
      }
      this.ws = null;
    }
    this.root.remove();
  }
}

export class CameraGridManager {
  constructor({ onControlSynced } = {}) {
    this.elGrid = document.getElementById("cam-grid");
    this.elEmpty = document.getElementById("cam-empty-state");
    this.elCountPill = document.getElementById("cam-count-pill");
    this.elAggFps = document.getElementById("cam-agg-fps");
    this.onControlSynced = onControlSynced;
    this.cards = new Map();

    // Layout toggle buttons (AUTO / 3-UP / 2-UP / 1-UP)
    const layoutBtns = document.querySelectorAll("[data-cam-layout]");
    layoutBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.getAttribute("data-cam-layout") || "auto";
        this.elGrid.dataset.layout = mode;
        layoutBtns.forEach((b) => b.classList.toggle("active", b === btn));
      });
    });

    this.ageTimer = window.setInterval(() => {
      const now = performance.now();
      for (const card of this.cards.values()) {
        card.refreshAge(now);
      }
      this.updateAggregateFps();
    }, 250);
  }

  update(cameras) {
    const seen = new Set();
    for (const cam of cameras) {
      seen.add(cam.name);
      let card = this.cards.get(cam.name);
      if (!card) {
        card = new CameraStreamCard(cam, {
          onFpsSample: () => this.updateAggregateFps(),
          onControlSynced: this.onControlSynced,
        });
        this.cards.set(cam.name, card);
        this.elGrid.appendChild(card.root);
      }
      card.updateStats(cam);
    }

    // Remove disappeared cameras cleanly with zero dangling sockets
    for (const [name, card] of this.cards.entries()) {
      if (!seen.has(name)) {
        card.dispose();
        this.cards.delete(name);
      }
    }

    const count = this.cards.size;
    this.elGrid.dataset.count = String(count);
    this.elEmpty.classList.toggle("hidden", count > 0);
    this.elCountPill.textContent = `${count} ${count === 1 ? "CAM" : "CAMS"}`;
    this.elCountPill.className = count > 0 ? "pill pill-cyan mono" : "pill pill-neutral mono";
    this.updateAggregateFps();
  }

  updateAggregateFps() {
    let total = 0;
    for (const card of this.cards.values()) {
      total += card.clientFps;
    }
    this.elAggFps.textContent = `${total.toFixed(1)} FPS TOTAL`;
  }

  dispose() {
    if (this.ageTimer !== null) {
      window.clearInterval(this.ageTimer);
      this.ageTimer = null;
    }
    for (const card of this.cards.values()) {
      card.dispose();
    }
    this.cards.clear();
  }
}
