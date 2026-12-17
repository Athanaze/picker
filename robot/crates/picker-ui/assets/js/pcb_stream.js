// Full-rate Rev-B2 hand PCB sample stream (/ws/pcb) for the PLOTS view.
//
// Wire format (see picker-server): one JSON "hello" text frame announcing the
// column layout, then binary frames of little-endian Int32 rows (stride
// columns per sample, `t_ms` relative to `t0_unix_ms`). Samples land in a
// preallocated column-major ring of typed arrays so a 60 s window at 500 Hz
// never allocates; charts read it through `fillColumns()`, which decimates
// to per-pixel-column min/max envelopes.

import { wsUrl } from "/ui/telemetry_ws.js";

const DEFAULT_CAPACITY = 1 << 16; // 65 536 samples ≈ 131 s at 500 Hz
// Sample gaps longer than this are drawn as breaks in the trace (PCB dropout).
const LIVE_GAP_MS = 120;
const STALL_MS = 1500;
const BACKOFF_MIN_MS = 500;
const BACKOFF_MAX_MS = 8000;

/** Column-major ring buffer of timestamped samples. */
export class SampleRing {
  constructor(channels, capacity = DEFAULT_CAPACITY) {
    // Power-of-two capacity so the physical slot is a cheap bit-mask.
    let cap = 1;
    while (cap < capacity) cap <<= 1;
    this.capacity = cap;
    this.mask = cap - 1;
    this.times = new Float64Array(cap);
    this.cols = new Map(channels.map((name) => [name, new Float32Array(cap).fill(Number.NaN)]));
    this.written = 0; // total samples ever pushed (logical index of the next slot)
    this.gapMs = LIVE_GAP_MS;
  }

  get size() {
    return Math.min(this.written, this.capacity);
  }

  get lastTime() {
    return this.written > 0 ? this.times[(this.written - 1) & this.mask] : Number.NaN;
  }

  clear() {
    this.written = 0;
  }

  /** Appends `n` rows of `stride` Int32 values; `colIndex` maps channel → column, `tIndex` = t_ms column. */
  pushRows(rows, n, stride, colIndex, tIndex, t0UnixMs) {
    const targets = [];
    for (const [name, arr] of this.cols) {
      const c = colIndex.get(name);
      targets.push({ arr, c: c === undefined ? -1 : c });
    }
    for (let r = 0; r < n; r += 1) {
      const base = r * stride;
      const p = this.written & this.mask;
      this.times[p] = t0UnixMs + rows[base + tIndex];
      for (let k = 0; k < targets.length; k += 1) {
        const t = targets[k];
        t.arr[p] = t.c >= 0 ? rows[base + t.c] : Number.NaN;
      }
      this.written += 1;
    }
  }

  latest(name) {
    const arr = this.cols.get(name);
    if (!arr || this.written === 0) return Number.NaN;
    return arr[(this.written - 1) & this.mask];
  }

  /** First logical index whose timestamp is >= t (binary search over the retained window). */
  lowerBound(t) {
    let lo = this.written - this.size;
    let hi = this.written;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (this.times[mid & this.mask] < t) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  /**
   * Decimates `series.live.key` (scaled by `series.live.scale`) inside
   * [tStart, tEnd) into `out` (a ColumnBuffer of `width` pixel columns).
   */
  fillColumns(series, tStart, tEnd, width, out) {
    out.reset();
    const arr = this.cols.get(series.live.key);
    if (!arr || this.written === 0 || tEnd <= tStart) return;
    const scale = series.live.scale;
    const k = width / (tEnd - tStart);
    const { times, mask } = this;
    for (let i = this.lowerBound(tStart); i < this.written; i += 1) {
      const p = i & mask;
      const t = times[p];
      if (t >= tEnd) break;
      const v = arr[p];
      if (v !== v) continue; // NaN: channel absent
      out.add(Math.floor((t - tStart) * k), v * scale, v * scale);
    }
  }
}

/**
 * Reconnecting /ws/pcb client feeding a SampleRing. Status callback receives
 * { state: "connecting"|"live"|"stalled"|"offline"|"stopped", rateHz }.
 */
export class PcbStream {
  constructor({ channels, capacity = DEFAULT_CAPACITY, onStatus }) {
    this.ring = new SampleRing(channels, capacity);
    this.onStatus = onStatus;
    this.ws = null;
    this.running = false;
    this.backoffMs = BACKOFF_MIN_MS;
    this.reconnectTimer = null;
    this.statusTimer = null;

    this.stride = 0;
    this.tIndex = 0;
    this.colIndex = new Map();
    this.t0UnixMs = 0;
    this.helloSeen = false;

    // Smoothed mapping from performance.now() to device wall clock, so the
    // live window scrolls smoothly between ~33 ms batches.
    this.clockOffsetMs = Number.NaN;
    this.lastRxPerf = 0;
    this.rateWindowSamples = 0;
    this.rateWindowStart = performance.now();
    this.rateHz = 0;
    this.state = "stopped";
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.backoffMs = BACKOFF_MIN_MS;
    this.connect();
    this.statusTimer = window.setInterval(() => this.tickStatus(), 500);
  }

  stop() {
    this.running = false;
    this.clearReconnect();
    if (this.statusTimer !== null) {
      window.clearInterval(this.statusTimer);
      this.statusTimer = null;
    }
    this.closeSocket();
    this.setState("stopped");
  }

  dispose() {
    this.stop();
  }

  /** Device wall-clock time (unix ms) corresponding to "now", or NaN before the first sample. */
  nowDeviceMs() {
    return performance.now() + this.clockOffsetMs;
  }

  connect() {
    if (!this.running) return;
    this.clearReconnect();
    this.closeSocket();
    this.helloSeen = false;
    this.setState("connecting");

    let sock;
    try {
      sock = new WebSocket(wsUrl("/ws/pcb"));
    } catch {
      this.scheduleReconnect();
      return;
    }
    sock.binaryType = "arraybuffer";
    this.ws = sock;

    sock.onopen = () => {
      if (this.ws !== sock) return;
      this.backoffMs = BACKOFF_MIN_MS;
      this.lastRxPerf = performance.now();
      this.setState("stalled");
    };
    sock.onmessage = (ev) => {
      if (this.ws !== sock) return;
      if (typeof ev.data === "string") this.handleHello(ev.data);
      else if (ev.data instanceof ArrayBuffer) this.handleSamples(ev.data);
    };
    sock.onerror = () => {
      // onclose drives reconnect
    };
    sock.onclose = () => {
      if (this.ws !== sock) return;
      this.ws = null;
      if (!this.running) return;
      this.setState("offline");
      this.scheduleReconnect();
    };
  }

  handleHello(text) {
    let msg;
    try {
      msg = JSON.parse(text);
    } catch {
      return;
    }
    if (!msg || msg.type !== "hello" || !Array.isArray(msg.columns)) return;
    this.colIndex = new Map(msg.columns.map((name, i) => [name, i]));
    this.stride = Number(msg.stride) || msg.columns.length;
    this.tIndex = this.colIndex.get("t_ms") ?? 0;
    this.t0UnixMs = Number(msg.t0_unix_ms) || 0;
    this.helloSeen = true;
  }

  handleSamples(buffer) {
    if (!this.helloSeen || this.stride <= 0 || buffer.byteLength < 4) return;
    const rows = new Int32Array(buffer, 0, buffer.byteLength >> 2);
    const n = Math.floor(rows.length / this.stride);
    if (n <= 0) return;

    // Server restarted / clock stepped backwards: drop history instead of drawing garbage.
    const firstT = this.t0UnixMs + rows[this.tIndex];
    if (this.ring.written > 0 && firstT < this.ring.lastTime - 1000) {
      this.ring.clear();
      this.clockOffsetMs = Number.NaN;
    }
    this.ring.pushRows(rows, n, this.stride, this.colIndex, this.tIndex, this.t0UnixMs);

    const now = performance.now();
    const estimate = this.ring.lastTime - now;
    if (!Number.isFinite(this.clockOffsetMs) || Math.abs(estimate - this.clockOffsetMs) > 1000) {
      this.clockOffsetMs = estimate;
    } else {
      this.clockOffsetMs += (estimate - this.clockOffsetMs) * 0.05;
    }
    this.lastRxPerf = now;
    this.rateWindowSamples += n;
    if (this.state !== "live") this.setState("live");
  }

  tickStatus() {
    const now = performance.now();
    const dt = now - this.rateWindowStart;
    if (dt >= 1000) {
      this.rateHz = (this.rateWindowSamples * 1000) / dt;
      this.rateWindowSamples = 0;
      this.rateWindowStart = now;
    }
    if (this.state === "live" && now - this.lastRxPerf > STALL_MS) {
      this.rateHz = 0;
      this.setState("stalled");
    } else {
      this.emit();
    }
  }

  setState(state) {
    this.state = state;
    if (state !== "live" && state !== "stalled") this.rateHz = 0;
    this.emit();
  }

  emit() {
    if (this.onStatus) this.onStatus({ state: this.state, rateHz: this.rateHz });
  }

  scheduleReconnect() {
    if (!this.running) return;
    this.clearReconnect();
    const delay = this.backoffMs + Math.floor(Math.random() * 200);
    this.backoffMs = Math.min(this.backoffMs * 2, BACKOFF_MAX_MS);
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

  closeSocket() {
    const sock = this.ws;
    this.ws = null;
    if (!sock) return;
    sock.onopen = null;
    sock.onmessage = null;
    sock.onerror = null;
    sock.onclose = null;
    try {
      sock.close();
    } catch {
      // ignore
    }
  }
}
