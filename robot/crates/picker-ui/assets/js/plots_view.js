// PLOTS view: live full-rate hand PCB strip charts (/ws/pcb), recording
// start/stop, the recordings browser, and whole-recording review plots.
//
// The /ws/pcb socket and the render loop only run while this view is
// visible; charts redraw at ~30 fps via requestAnimationFrame in live mode
// and on demand (resize, data load, legend toggle) when paused or reviewing.

import { PcbStream } from "/ui/pcb_stream.js";
import { RecordingControls, RecordingsBrowser, apiGetJson, csvUrl, describeSpan } from "/ui/recordings_panel.js";
import { RecordingSeriesSource, StripChart } from "/ui/strip_chart.js";
import { showToast } from "/ui/telemetry_ws.js";
import {
  escapeHtml,
  formatClock,
  formatCount,
  formatDayLong,
  formatDuration,
  zurichTzAbbrev,
} from "/ui/zurich_format.js";

const FRAME_MS = 1000 / 30 - 2;
const LEGEND_MS = 200;
// Draw slightly behind the newest sample so ~33 ms batches never leave a ragged right edge.
const LIVE_LAG_MS = 60;
const WINDOWS_S = [5, 10, 30, 60];
const DEFAULT_WINDOW_S = 10;

const FINGER_COLORS = ["#22d3ee", "#a78bfa", "#f59e0b", "#34d399"];
const AXIS_COLORS = ["#f87171", "#4ade80", "#60a5fa"];

function axisSeries(prefix, liveKey, recKey, scale) {
  return ["X", "Y", "Z"].map((axis, i) => ({
    label: `${prefix}${axis}`,
    color: AXIS_COLORS[i],
    live: { key: liveKey.replace("?", axis.toLowerCase()), scale },
    rec: { key: recKey.replace("?", axis.toLowerCase()), scale },
  }));
}

/** Chart groups; `live` keys are /ws/pcb columns, `rec` keys are recording CSV/series channels. */
export const CHART_GROUPS = [
  {
    id: "force",
    title: "FINGER FORCE",
    unit: "N",
    minSpan: 1,
    floor: 0,
    decimals: 2,
    series: ["Thumb", "Index", "Middle", "Ring"].map((finger, i) => ({
      label: `F${i + 1} ${finger}`,
      color: FINGER_COLORS[i],
      live: { key: `fsr${i + 1}_mn`, scale: 1e-3 },
      rec: { key: `fsr${i + 1}_mN`, scale: 1e-3 },
    })),
  },
  {
    id: "accel",
    title: "ACCELERATION",
    unit: "g",
    minSpan: 2,
    decimals: 2,
    series: axisSeries("A", "a?_mg", "a?_mg", 1e-3),
  },
  {
    id: "gyro",
    title: "ANGULAR RATE",
    unit: "°/s",
    minSpan: 20,
    decimals: 1,
    series: axisSeries("G", "g?_mdps", "g?_mdps", 1e-3),
  },
  {
    id: "mic",
    title: "MICROPHONE",
    unit: "LSB",
    minSpan: 20,
    floor: 0,
    decimals: 0,
    series: [
      { label: "RMS", color: "#22d3ee", live: { key: "mic_rms", scale: 1 }, rec: { key: "mic_rms", scale: 1 } },
      { label: "1–6 kHz", color: "#f59e0b", live: { key: "mic_band", scale: 1 }, rec: { key: "mic_band", scale: 1 } },
    ],
  },
  {
    id: "supply",
    title: "SUPPLY RAILS",
    unit: "V",
    minSpan: 0.5,
    decimals: 3,
    series: [
      { label: "VBUS", color: "#fbbf24", live: { key: "vbus_mv", scale: 1e-3 }, rec: { key: "vbus_mV", scale: 1e-3 } },
      { label: "VDDA", color: "#38bdf8", live: { key: "vdda_mv", scale: 1e-3 }, rec: { key: "vdda_mV", scale: 1e-3 } },
    ],
  },
  {
    id: "temp",
    title: "DIE TEMPERATURE",
    unit: "°C",
    minSpan: 2,
    decimals: 1,
    series: [
      { label: "MCU die", color: "#fb7185", live: { key: "temp_c_x10", scale: 0.1 }, rec: { key: "temp_C", scale: 1 } },
    ],
  },
];

const LIVE_CHANNELS = [...new Set(CHART_GROUPS.flatMap((g) => g.series.map((s) => s.live.key)))];

const STREAM_UI = {
  connecting: { pill: "pill-warn", dot: "dot-warn", text: "CONNECTING", overlay: "CONNECTING TO HAND PCB STREAM…" },
  live: { pill: "pill-ok", dot: "dot-ok", text: "LIVE", overlay: null },
  stalled: { pill: "pill-warn", dot: "dot-warn", text: "NO DATA", overlay: "NO HAND PCB SAMPLES · IS THE PCB CONNECTED?" },
  offline: { pill: "pill-danger", dot: "dot-danger", text: "OFFLINE", overlay: "PCB STREAM DISCONNECTED · RECONNECTING…" },
  stopped: { pill: "pill-neutral", dot: "dot-neutral", text: "IDLE", overlay: null },
};

export class PlotsView {
  constructor({ rootEl }) {
    this.rootEl = rootEl;
    this.mounted = false;
    this.visible = false;
    this.mode = "live"; // "live" | "review"
    this.windowS = DEFAULT_WINDOW_S;
    this.paused = false;
    this.pausedEndMs = Number.NaN;
    this.review = null; // { meta, source, token }
    this.reviewToken = 0;
    this.latestRecording = undefined;
    this.streamStatus = { state: "stopped", rateHz: 0 };

    this.charts = [];
    this.rafId = null;
    this.dirty = false;
    this.lastDraw = 0;
    this.lastLegend = 0;
    this.clockTimer = null;
    this._frame = (ts) => this.frame(ts);
  }

  setVisible(visible) {
    if (visible === this.visible) return;
    this.visible = visible;
    if (visible) {
      if (!this.mounted) this.mount();
      this.controls.setActive(this.latestRecording);
      this.browser.setActive(this.latestRecording);
      this.stream.start();
      this.browser.startPolling();
      this.tickClock();
      this.clockTimer = window.setInterval(() => this.tickClock(), 1000);
      this.requestDraw();
    } else if (this.mounted) {
      this.stream.stop();
      this.browser.stopPolling();
      window.clearInterval(this.clockTimer);
      this.clockTimer = null;
      if (this.rafId !== null) {
        window.cancelAnimationFrame(this.rafId);
        this.rafId = null;
      }
    }
  }

  /** Fan-in from the /ws/telemetry snapshot (`raw.recording`). */
  updateTelemetry(telemetry) {
    const rec = telemetry?.raw?.recording;
    if (rec === undefined) return;
    this.latestRecording = rec;
    if (this.visible) {
      this.controls.setActive(rec);
      this.browser.setActive(rec);
    }
  }

  dispose() {
    this.setVisible(false);
    if (!this.mounted) return;
    this.stream.dispose();
    this.browser.dispose();
    for (const chart of this.charts) chart.dispose();
  }

  // ---------------------------------------------------------------- mounting

  mount() {
    this.rootEl.innerHTML = `
      <section class="panel rec-panel" aria-label="Recording controls"></section>
      <div class="plots-layout">
        <section class="panel plots-panel" aria-label="Hand PCB plots">
          <div class="panel-header">
            <div class="panel-title-group">
              <span class="panel-dot dot-neutral" data-el="led"></span>
              <h2 class="panel-title" data-el="title">LIVE HAND PCB · 500 Hz</h2>
              <span class="pill pill-neutral mono plots-live-only" data-el="conn">IDLE</span>
              <span class="pill pill-neutral mono plots-live-only" data-el="rate" title="Samples per second received over /ws/pcb">0 S/s</span>
            </div>
            <div class="panel-controls">
              <span class="meta-readout mono plots-clock" data-el="clock" title="Current time in Zurich">--:--:--</span>
              <div class="plots-live-controls" data-el="live-controls">
                <div class="segmented" role="group" aria-label="Time window">
                  ${WINDOWS_S.map(
                    (s) => `<button type="button" class="seg-btn${s === this.windowS ? " active" : ""}" data-window="${s}">${s} s</button>`,
                  ).join("")}
                </div>
                <button type="button" class="btn btn-ghost btn-xs mono plots-pause" data-el="pause" aria-pressed="false">❚❚ PAUSE</button>
              </div>
            </div>
          </div>
          <div class="plots-review-bar hidden" data-el="review-bar">
            <div class="plots-review-info">
              <span class="pill pill-cyan mono">REVIEW</span>
              <div class="plots-review-text">
                <div class="plots-review-title" data-el="review-title"></div>
                <div class="plots-review-sub mono" data-el="review-sub"></div>
              </div>
            </div>
            <div class="plots-review-actions">
              <a class="btn btn-ghost btn-sm" data-el="review-csv" download>⤓ CSV</a>
              <button type="button" class="btn btn-primary btn-sm" data-el="back">← Back to live</button>
            </div>
          </div>
          <div class="plots-grid" data-el="grid"></div>
        </section>
        <aside class="panel recs-panel" aria-label="Recordings"></aside>
      </div>`;

    const q = (name) => this.rootEl.querySelector(`[data-el="${name}"]`);
    this.el = {
      led: q("led"),
      title: q("title"),
      conn: q("conn"),
      rate: q("rate"),
      clock: q("clock"),
      liveControls: q("live-controls"),
      pause: q("pause"),
      reviewBar: q("review-bar"),
      reviewTitle: q("review-title"),
      reviewSub: q("review-sub"),
      reviewCsv: q("review-csv"),
      back: q("back"),
      grid: q("grid"),
    };
    this.plotsPanelEl = this.rootEl.querySelector(".plots-panel");

    this.charts = CHART_GROUPS.map((group) => {
      const chart = new StripChart(group, { onResize: () => this.requestDraw() });
      this.el.grid.appendChild(chart.el);
      return chart;
    });

    this.controls = new RecordingControls({
      root: this.rootEl.querySelector(".rec-panel"),
      onChanged: (meta) => {
        this.browser.setActive(meta);
        this.browser.refresh();
      },
    });
    this.browser = new RecordingsBrowser({
      root: this.rootEl.querySelector(".recs-panel"),
      onPlot: (meta) => this.openReview(meta),
    });
    this.stream = new PcbStream({
      channels: LIVE_CHANNELS,
      onStatus: (status) => this.applyStreamStatus(status),
    });

    this.rootEl.querySelectorAll("[data-window]").forEach((btn) => {
      btn.addEventListener("click", () => this.setWindow(Number(btn.dataset.window)));
    });
    this.el.pause.addEventListener("click", () => this.setPaused(!this.paused));
    this.el.back.addEventListener("click", () => this.backToLive());

    this.mounted = true;
  }

  // ------------------------------------------------------------ live controls

  setWindow(seconds) {
    this.windowS = seconds;
    this.rootEl.querySelectorAll("[data-window]").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.window) === seconds);
    });
    for (const chart of this.charts) chart.resetScale();
    this.requestDraw();
  }

  setPaused(paused) {
    this.paused = paused;
    this.pausedEndMs = paused ? this.liveEndMs() : Number.NaN;
    this.el.pause.textContent = paused ? "▶ RESUME" : "❚❚ PAUSE";
    this.el.pause.classList.toggle("is-paused", paused);
    this.el.pause.setAttribute("aria-pressed", String(paused));
    this.applyStreamStatus(this.streamStatus);
    this.requestDraw();
  }

  applyStreamStatus(status) {
    this.streamStatus = status;
    if (!this.mounted) return;
    const ui = STREAM_UI[status.state] || STREAM_UI.stopped;
    const text = this.paused && status.state === "live" ? "PAUSED" : ui.text;
    const pill = this.paused && status.state === "live" ? "pill-cyan" : ui.pill;
    this.el.conn.className = `pill mono plots-live-only ${pill}`;
    this.el.conn.textContent = text;
    this.el.led.className = `panel-dot ${ui.dot}`;
    this.el.rate.textContent = `${Math.round(status.rateHz)} S/s`;
    this.el.rate.className = `pill mono plots-live-only ${status.rateHz > 0 ? "pill-cyan" : "pill-neutral"}`;
    if (this.mode === "live") {
      const overlay = ui.overlay;
      for (const chart of this.charts) chart.setOverlay(overlay);
    }
  }

  tickClock() {
    const now = Date.now();
    this.el.clock.textContent = `ZURICH ${formatClock(now)} ${zurichTzAbbrev(now)}`;
  }

  // ---------------------------------------------------------------- review

  async openReview(meta) {
    const token = ++this.reviewToken;
    this.mode = "review";
    this.review = { meta, source: null };
    this.browser.setSelected(meta.id);
    this.applyMode();
    for (const chart of this.charts) {
      chart.resetScale();
      chart.setLegendValues([]);
      chart.setOverlay("LOADING RECORDING…");
    }
    this.requestDraw();
    const top = this.plotsPanelEl.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight * 0.6) {
      this.plotsPanelEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    const width = Math.max(...this.charts.map((c) => c.plotWidth), 0);
    const points = Math.min(4000, Math.max(300, width || 1200));
    let data;
    try {
      data = await apiGetJson(`/recordings/${encodeURIComponent(meta.id)}/series?points=${points}`);
    } catch (err) {
      if (token !== this.reviewToken) return;
      showToast(`Could not load recording: ${err.message || err}`, "danger", 4200);
      for (const chart of this.charts) chart.setOverlay("COULD NOT LOAD RECORDING");
      return;
    }
    if (token !== this.reviewToken) return;

    const source = new RecordingSeriesSource(data || {});
    this.review.source = source;
    const empty = source.tS.length === 0;
    for (const chart of this.charts) {
      chart.setOverlay(empty ? "NO SAMPLES IN THIS RECORDING" : null);
      chart.setLegendValues(
        chart.group.series.map((s) => {
          const ext = source.extent(s);
          const d = chart.group.decimals;
          return ext ? `${ext[0].toFixed(d)} … ${ext[1].toFixed(d)}` : "--";
        }),
      );
    }
    this.requestDraw();
  }

  backToLive() {
    this.reviewToken += 1;
    this.mode = "live";
    this.review = null;
    this.browser.setSelected(null);
    for (const chart of this.charts) chart.resetScale();
    this.applyMode();
    this.applyStreamStatus(this.streamStatus);
    this.requestDraw();
  }

  applyMode() {
    const reviewing = this.mode === "review";
    this.el.reviewBar.classList.toggle("hidden", !reviewing);
    this.el.liveControls.classList.toggle("hidden", reviewing);
    this.plotsPanelEl.classList.toggle("is-review", reviewing);
    this.el.title.textContent = reviewing ? "RECORDING REVIEW · MIN/MAX ENVELOPE" : "LIVE HAND PCB · 500 Hz";
    if (!reviewing) return;

    const meta = this.review.meta;
    const notes = [];
    if (Number(meta.dropped_samples) > 0) notes.push(`⚠ ${formatCount(meta.dropped_samples)} dropped`);
    if (meta.interrupted) notes.push("⚠ interrupted");
    this.el.reviewTitle.textContent = meta.label || "Untitled recording";
    this.el.reviewSub.innerHTML = [
      escapeHtml(formatDayLong(meta.start_unix_ms)),
      escapeHtml(describeSpan(meta)),
      escapeHtml(formatDuration(meta.duration_s)),
      `${escapeHtml(formatCount(meta.samples))} samples`,
      ...notes.map((n) => `<span class="recs-warn">${escapeHtml(n)}</span>`),
    ].join(" · ");
    this.el.reviewCsv.href = csvUrl(meta.id);
  }

  // ---------------------------------------------------------------- render loop

  requestDraw() {
    this.dirty = true;
    this.scheduleFrame();
  }

  scheduleFrame() {
    if (this.rafId === null && this.visible) {
      this.rafId = window.requestAnimationFrame(this._frame);
    }
  }

  frame(ts) {
    this.rafId = null;
    const continuous = this.mode === "live" && !this.paused;
    if (continuous && !this.dirty && ts - this.lastDraw < FRAME_MS) {
      this.scheduleFrame();
      return;
    }
    this.dirty = false;
    this.lastDraw = ts;
    if (this.mode === "live") this.drawLive(ts);
    else this.drawReview();
    if (continuous) this.scheduleFrame();
  }

  liveEndMs() {
    const t = this.stream.nowDeviceMs() - LIVE_LAG_MS;
    return Number.isFinite(t) ? t : Date.now();
  }

  drawLive(ts) {
    const ring = this.stream.ring;
    const tEnd = this.paused && Number.isFinite(this.pausedEndMs) ? this.pausedEndMs : this.liveEndMs();
    const tStart = tEnd - this.windowS * 1000;
    for (const chart of this.charts) chart.draw(ring, tStart, tEnd, true);

    if (!this.paused && ts - this.lastLegend >= LEGEND_MS) {
      this.lastLegend = ts;
      for (const chart of this.charts) {
        chart.setLegendValues(
          chart.group.series.map((s) => {
            const v = ring.latest(s.live.key) * s.live.scale;
            return Number.isFinite(v) ? v.toFixed(chart.group.decimals) : "--";
          }),
        );
      }
    }
  }

  drawReview() {
    const source = this.review?.source;
    if (!source) {
      for (const chart of this.charts) chart.clear();
      return;
    }
    for (const chart of this.charts) chart.draw(source, source.tStart, source.tEnd, false);
  }
}
