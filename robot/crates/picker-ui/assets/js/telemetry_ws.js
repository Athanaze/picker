// WebSocket telemetry client with rAF coalescing, automatic reconnect,
// REST /state fallback while disconnected, and defensive schema normalization.

export function wsUrl(path) {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}${path}`;
}

export async function apiPostJson(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload === undefined ? {} : payload),
  });
  let data = null;
  const text = await res.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { raw: text };
    }
  }
  return { ok: res.ok, status: res.status, data };
}

export function showToast(message, level = "info", durationMs = 2800) {
  const stack = document.getElementById("toast-stack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast ${level === "ok" ? "toast-ok" : level === "warn" ? "toast-warn" : level === "danger" ? "toast-danger" : ""}`;
  el.textContent = message;
  stack.appendChild(el);
  while (stack.children.length > 4) {
    stack.removeChild(stack.firstChild);
  }
  window.setTimeout(() => {
    el.style.opacity = "0";
    el.style.transform = "translateY(4px)";
    window.setTimeout(() => el.remove(), 220);
  }, durationMs);
}

export function formatCrashReason(reason) {
  if (!reason) return "none";
  if (typeof reason === "string") return reason;
  if (typeof reason === "object") {
    const kind = reason.kind || reason.type || "unknown";
    switch (kind) {
      case "imu_hardware_int1":
        return "IMU Hardware INT1 (<1 ms impact latch)";
      case "accel_magnitude":
        return `Accel Magnitude (${num(reason.norm_g, 2)} g > ${num(reason.limit_g, 2)} g)`;
      case "accel_jerk":
        return `Accel Jerk (${num(reason.delta_g, 2)} g > ${num(reason.limit_g, 2)} g)`;
      case "acoustic_impact":
        return `Acoustic Impact (rms=${reason.rms_lsb ?? "?"}, band=${reason.band_rms ?? "?"})`;
      case "fsr_over_force":
        return `FSR Over-Force (F${(reason.finger ?? 0) + 1}: ${((reason.force_mn ?? 0) / 1000).toFixed(2)} N)`;
      case "fsr_short_circuit":
        return `FSR Short Circuit (mask=0x${Number(reason.short_mask ?? 0).toString(16)})`;
      case "pcb_telemetry_stale":
        return `PCB Telemetry Stale (${((reason.age_us ?? 0) / 1000).toFixed(1)} ms)`;
      case "rover_tag_stale":
        return `Rover AprilTag Stale (${((reason.age_us ?? 0) / 1000).toFixed(1)} ms)`;
      case "manual_operator":
        return "Manual Operator E-STOP";
      default:
        return `${kind} ${JSON.stringify(reason)}`;
    }
  }
  return String(reason);
}

function num(v, digits = 1) {
  return typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "--";
}

function normalizeSystem(raw) {
  const sys = raw.sys || raw.system || raw.host || null;
  if (!sys) return null;
  const ramUsedMb =
    sys.ram_used_mb ??
    sys.mem_used_mb ??
    (typeof sys.ram_used_kb === "number" ? sys.ram_used_kb / 1024 : null);
  const ramTotalMb =
    sys.ram_total_mb ??
    sys.mem_total_mb ??
    (typeof sys.ram_total_kb === "number" ? sys.ram_total_kb / 1024 : null);

  let throttledHex = sys.throttled_hex ?? null;
  let throttledBits = typeof sys.throttled === "number" ? sys.throttled : null;
  if (throttledBits === null && typeof throttledHex === "string") {
    const parsed = Number.parseInt(throttledHex, 16);
    if (Number.isFinite(parsed)) throttledBits = parsed;
  }
  if (throttledHex === null && throttledBits !== null) {
    throttledHex = `0x${throttledBits.toString(16)}`;
  }

  return {
    hostname: sys.hostname || sys.host || "--",
    ramUsedMb,
    ramTotalMb,
    cpuPct: sys.cpu_pct ?? sys.cpu_percent ?? sys.cpu_usage_pct ?? null,
    cpuTempC: sys.cpu_temp_c ?? sys.temp_c ?? sys.soc_temp_c ?? null,
    throttledHex,
    throttledBits,
  };
}

function normalizeSafety(raw) {
  const estop = raw.estop || null;
  const safety = raw.safety || null;
  const lastCrash = estop?.last_crash || safety?.last_crash || null;
  const agent = raw.agent || raw.llm || null;

  const latched = Boolean(
    estop?.latched ?? estop?.estop_latched ?? safety?.estop_latched ?? false
  );
  const reason = estop?.reason ?? lastCrash?.reason ?? null;
  const latencyUs = estop?.latency_us ?? lastCrash?.latency_us ?? null;
  const crashCount = estop?.crash_count ?? safety?.crash_count ?? 0;
  const blockedLlmActions =
    estop?.blocked_llm_actions ??
    estop?.blocked_actions ??
    safety?.blocked_llm_actions ??
    agent?.estop_blocked_count ??
    agent?.blocked_count ??
    0;

  return {
    latched,
    reason,
    latencyUs,
    crashCount,
    blockedLlmActions,
    motionActive: Boolean(safety?.motion_active ?? estop?.motion_active ?? false),
    pcbAgeUs: safety?.pcb_age_us ?? raw.pcb_age_us ?? null,
    lastCrash,
  };
}

function normalizeCamera(cam) {
  const s = cam.stats ? cam.stats : cam;
  const name = s.name || "cam";
  const transport = s.transport || inferTransport(s.source, name);
  return {
    name,
    transport,
    source: s.source || transport,
    connected: Boolean(s.connected ?? s.online ?? false),
    fps: typeof s.fps === "number" ? s.fps : null,
    wireMs: typeof s.wire_ms === "number" ? s.wire_ms : null,
    frameBytes: s.frame_bytes ?? s.last_frame_bytes ?? 0,
    width: s.width ?? 0,
    height: s.height ?? 0,
    rotationDeg: [0, 90, 180, 270].includes(s.rotation_deg) ? s.rotation_deg : 0,
    seq: s.seq ?? s.last_seq ?? 0,
    captureTsUs: s.capture_ts_us ?? s.last_capture_us ?? 0,
    dropCount: s.drop_count ?? s.frames_overwritten ?? 0,
    crcErrors: s.crc_errors ?? 0,
    controllable:
      Boolean(s.controllable) ||
      transport === "serial-ov2640" ||
      name.toLowerCase().includes("ov2640"),
  };
}

function inferTransport(source, name) {
  const src = String(source || "").toLowerCase();
  const n = String(name || "").toLowerCase();
  if (src.includes("ov2640") || n.includes("ov2640") || src.includes("ttyama")) {
    return "serial-ov2640";
  }
  if (src.includes("ov7670") || n.includes("ov7670") || src.includes("ttyusb")) {
    return "serial-ov7670";
  }
  if (src.includes("mock")) return "mock";
  if (src.startsWith("/dev/video") || src.includes("picker-webcam") || src.includes("picker-cam")) {
    return "v4l2";
  }
  if (src.startsWith("http")) return "esp32-http";
  return src || "camera";
}

function normalizeAgent(raw) {
  const a = raw.agent || raw.llm || null;
  if (!a) return null;
  const outcome = a.last_outcome || null;
  const llmLatMs =
    a.last_latency_ms ??
    (typeof a.last_llm_latency_us === "number" ? a.last_llm_latency_us / 1000 : null) ??
    (typeof outcome?.llm_latency_us === "number" ? outcome.llm_latency_us / 1000 : null);
  const totalLatMs =
    a.last_total_latency_ms ??
    (typeof a.last_total_latency_us === "number" ? a.last_total_latency_us / 1000 : null) ??
    (typeof outcome?.total_latency_us === "number" ? outcome.total_latency_us / 1000 : null);

  return {
    endpoint: a.endpoint ?? a.llm_endpoint ?? "",
    model: a.model ?? a.llm_model ?? "",
    loopHz: a.loop_hz ?? a.loopHz ?? 1.0,
    running: Boolean(a.running ?? a.enabled ?? false),
    inFlight: Boolean(a.in_flight ?? a.stepping ?? false),
    ticks: a.ticks ?? a.tick_count ?? a.step_count ?? outcome?.step ?? 0,
    lastLatencyMs: llmLatMs,
    lastTotalLatencyMs: totalLatMs,
    lastAction: a.last_action ?? outcome?.action ?? null,
    lastStatusCode: a.last_status_code ?? outcome?.status_code ?? null,
    lastEstopBlocked: Boolean(a.last_estop_blocked ?? outcome?.estop_blocked ?? false),
    blockedCount: a.estop_blocked_count ?? a.blocked_count ?? 0,
    lastError: a.last_error ?? null,
  };
}

function normalizeCamArm(raw) {
  const c = raw.cam_arm || raw.camArm || null;
  if (!c || typeof c !== "object") return null;
  return {
    connected: Boolean(c.connected),
    enabled: Boolean(c.enabled),
    backend: String(c.backend || "disabled"),
    panDeg: typeof c.pan_deg === "number" ? c.pan_deg : 0,
    pitchDeg: typeof c.pitch_deg === "number" ? c.pitch_deg : 45,
    targetPanDeg: typeof c.target_pan_deg === "number" ? c.target_pan_deg : 0,
    targetPitchDeg: typeof c.target_pitch_deg === "number" ? c.target_pitch_deg : 45,
    panMinDeg: typeof c.pan_min_deg === "number" ? c.pan_min_deg : -90,
    panMaxDeg: typeof c.pan_max_deg === "number" ? c.pan_max_deg : 90,
    pitchMinDeg: typeof c.pitch_min_deg === "number" ? c.pitch_min_deg : 0,
    pitchMaxDeg: typeof c.pitch_max_deg === "number" ? c.pitch_max_deg : 85,
    panPulseUs: typeof c.pan_pulse_us === "number" ? c.pan_pulse_us : 0,
    pitchPulseUs: typeof c.pitch_pulse_us === "number" ? c.pitch_pulse_us : 0,
  };
}

export function normalizeTelemetry(raw) {
  if (!raw || typeof raw !== "object") return null;
  const cameras = Array.isArray(raw.cameras) ? raw.cameras.map(normalizeCamera) : [];
  return {
    mode: raw.mode || "hardware",
    hostUs: raw.host_us ?? 0,
    uptimeUs: raw.uptime_us ?? 0,
    actionCount: raw.action_count ?? 0,
    sys: normalizeSystem(raw),
    estop: normalizeSafety(raw),
    cameras,
    armHand: raw.arm_hand || raw.arm || null,
    camArm: normalizeCamArm(raw),
    pcbOnline: Boolean(raw.pcb_online ?? Boolean(raw.pcb)),
    pcbRxSamples: raw.pcb_rx_samples ?? 0,
    pcbBadCrc: raw.pcb_bad_crc ?? 0,
    pcb: raw.pcb || null,
    pcbStatus: raw.pcb_status_json || null,
    agent: normalizeAgent(raw),
    raw,
  };
}

export class TelemetryClient {
  constructor({ onTelemetry, onStatus }) {
    this.onTelemetry = onTelemetry;
    this.onStatus = onStatus;
    this.ws = null;
    this.disposed = false;
    this.backoffMs = 250;
    this.reconnectTimer = null;
    this.fallbackTimer = null;
    this.pendingPayload = null;
    this.rafId = null;
    this.msgCountWindow = 0;
    this.lastRateTs = performance.now();
    this.rxHz = 0;

    this._onVisibility = () => {
      if (!document.hidden && !this.disposed && (!this.ws || this.ws.readyState > WebSocket.OPEN)) {
        this.backoffMs = 250;
        this.connect();
      }
    };
    this._onOnline = () => {
      if (!this.disposed && (!this.ws || this.ws.readyState > WebSocket.OPEN)) {
        this.backoffMs = 250;
        this.connect();
      }
    };
    document.addEventListener("visibilitychange", this._onVisibility);
    window.addEventListener("online", this._onOnline);
  }

  start() {
    this.fetchStateOnce();
    this.connect();
    this.startFallbackPoller();
  }

  connect() {
    if (this.disposed) return;
    this.clearReconnectTimer();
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

    this.emitStatus("reconnecting", 0);
    let sock;
    try {
      sock = new WebSocket(wsUrl("/ws/telemetry"));
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.ws = sock;

    sock.onopen = () => {
      if (this.disposed || this.ws !== sock) return;
      this.backoffMs = 250;
      this.stopFallbackPoller();
      this.emitStatus("connected", this.rxHz);
    };

    sock.onmessage = (ev) => {
      if (this.disposed || this.ws !== sock) return;
      if (typeof ev.data !== "string") return;
      let parsed;
      try {
        parsed = JSON.parse(ev.data);
      } catch {
        return;
      }
      this.trackRate();
      this.enqueueTelemetry(parsed);
    };

    sock.onerror = () => {
      // onclose handles reconnect cleanly
    };

    sock.onclose = () => {
      if (this.disposed || this.ws !== sock) return;
      this.ws = null;
      this.emitStatus("reconnecting", 0);
      this.startFallbackPoller();
      this.scheduleReconnect();
    };
  }

  trackRate() {
    this.msgCountWindow += 1;
    const now = performance.now();
    const dt = now - this.lastRateTs;
    if (dt >= 1000) {
      this.rxHz = (this.msgCountWindow * 1000) / dt;
      this.msgCountWindow = 0;
      this.lastRateTs = now;
      this.emitStatus("connected", this.rxHz);
    }
  }

  enqueueTelemetry(raw) {
    this.pendingPayload = raw;
    if (this.rafId !== null) return;
    this.rafId = window.requestAnimationFrame(() => {
      this.rafId = null;
      const latest = this.pendingPayload;
      this.pendingPayload = null;
      if (!latest || this.disposed) return;
      const normalized = normalizeTelemetry(latest);
      if (normalized) {
        this.onTelemetry(normalized);
      }
    });
  }

  async fetchStateOnce() {
    if (this.disposed) return;
    try {
      const res = await fetch("/state", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      if (!this.disposed) {
        this.enqueueTelemetry(data);
      }
    } catch {
      // ignore transient network errors
    }
  }

  startFallbackPoller() {
    if (this.fallbackTimer !== null || this.disposed) return;
    this.fallbackTimer = window.setInterval(() => {
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        this.fetchStateOnce();
      }
    }, 1500);
  }

  stopFallbackPoller() {
    if (this.fallbackTimer !== null) {
      window.clearInterval(this.fallbackTimer);
      this.fallbackTimer = null;
    }
  }

  scheduleReconnect() {
    if (this.disposed) return;
    this.clearReconnectTimer();
    const jitter = Math.floor(Math.random() * 120);
    const delay = this.backoffMs + jitter;
    this.backoffMs = Math.min(this.backoffMs * 2, 2000);
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  clearReconnectTimer() {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  emitStatus(state, hz) {
    if (this.onStatus) {
      this.onStatus({ state, hz });
    }
  }

  dispose() {
    this.disposed = true;
    this.clearReconnectTimer();
    this.stopFallbackPoller();
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    document.removeEventListener("visibilitychange", this._onVisibility);
    window.removeEventListener("online", this._onOnline);
    if (this.ws) {
      try {
        this.ws.close();
      } catch {
        // ignore
      }
      this.ws = null;
    }
  }
}
