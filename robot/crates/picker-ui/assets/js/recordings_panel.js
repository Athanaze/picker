// Hand-PCB recording controls, the Zurich-day-grouped recordings browser, and
// the global header REC indicator.
//
// Backend contract (picker-server):
//   GET  /recordings              → { dir, active: RecordingMeta|null, recordings: RecordingMeta[] }
//   POST /recordings/start {label} → RecordingMeta   (409 if already recording)
//   POST /recordings/stop  {}      → RecordingMeta   (409 if idle)
//   GET  /recordings/{id}/csv     → CSV download
// plus `recording: RecordingMeta|null` in every /ws/telemetry snapshot.

import { apiPostJson, showToast } from "/ui/telemetry_ws.js";
import {
  escapeHtml,
  formatBytes,
  formatClock,
  formatCount,
  formatDayLong,
  formatDayShort,
  formatDuration,
  formatElapsed,
  relativeDayLabel,
  zurichDayKey,
  zurichTzAbbrev,
} from "/ui/zurich_format.js";

const LIST_POLL_MS = 10_000;
// After a start/stop round-trip, ignore contradicting telemetry snapshots that
// were already in flight for this long.
const OPTIMISTIC_HOLD_MS = 2000;

export async function apiGetJson(path) {
  const res = await fetch(path, { cache: "no-store" });
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) throw new Error(errorDetail({ status: res.status, data }));
  return data;
}

function errorDetail({ status, data }) {
  return data?.detail || data?.error || data?.raw || `HTTP ${status}`;
}

export function csvUrl(id) {
  return `/recordings/${encodeURIComponent(id)}/csv`;
}

/** "Started 20:37:10 (Thu 17 Dec 2026, CET)". */
export function describeStart(meta) {
  const ms = meta.start_unix_ms;
  return `${formatClock(ms)} (${formatDayShort(ms)}, ${zurichTzAbbrev(ms)})`;
}

/** "20:37:10 → 20:41:02 CET" (open-ended while active). */
export function describeSpan(meta) {
  const start = formatClock(meta.start_unix_ms);
  const tz = zurichTzAbbrev(meta.start_unix_ms);
  // Interrupted recordings may lack an end stamp; derive it from the duration.
  const endMs = Number.isFinite(meta.end_unix_ms)
    ? meta.end_unix_ms
    : meta.active
      ? null
      : meta.start_unix_ms + (Number(meta.duration_s) || 0) * 1000;
  if (endMs === null) return `${start} → now ${tz}`;
  const sameDay = zurichDayKey(endMs) === zurichDayKey(meta.start_unix_ms);
  return `${start} → ${formatClock(endMs)}${sameDay ? "" : ` (${formatDayShort(endMs)})`} ${tz}`;
}

function recordingTitle(meta) {
  return meta.label ? meta.label : "Untitled recording";
}

// ============================================================================
// Start / stop controls
// ============================================================================

export class RecordingControls {
  /** @param {{ root: HTMLElement, onChanged?: (meta: object|null) => void }} opts */
  constructor({ root, onChanged }) {
    this.root = root;
    this.onChanged = onChanged;
    this.active = null;
    this.pending = false;
    this.hold = null; // { until, active: bool, id }

    root.innerHTML = `
      <div class="rec-status">
        <span class="rec-badge pill pill-neutral mono"><span class="rec-dot"></span><span class="rec-badge-text">STANDBY</span></span>
        <div class="rec-text">
          <div class="rec-headline">Record hand PCB data</div>
          <div class="rec-sub mono">Every sample at full rate → CSV, named by Zurich start time</div>
        </div>
      </div>
      <div class="rec-stats mono hidden">
        <div class="rec-stat rec-stat-elapsed"><span class="rec-stat-k">ELAPSED</span><span class="rec-stat-v" data-f="elapsed">00:00:00</span></div>
        <div class="rec-stat"><span class="rec-stat-k">SAMPLES</span><span class="rec-stat-v" data-f="samples">0</span></div>
        <div class="rec-stat"><span class="rec-stat-k">DROPPED</span><span class="rec-stat-v" data-f="dropped">0</span></div>
        <div class="rec-stat"><span class="rec-stat-k">SIZE</span><span class="rec-stat-v" data-f="bytes">0 B</span></div>
      </div>
      <form class="rec-form" autocomplete="off">
        <input class="ctrl-input rec-label-input" type="text" maxlength="64" spellcheck="false"
          placeholder="Label (optional), e.g. grip test" aria-label="Recording label">
        <button type="submit" class="btn btn-rec-start"><span class="rec-btn-dot"></span>Start recording</button>
      </form>
      <button type="button" class="btn btn-rec-stop hidden"><span class="rec-btn-square"></span>Stop</button>`;

    this.badgeEl = root.querySelector(".rec-badge");
    this.badgeTextEl = root.querySelector(".rec-badge-text");
    this.headlineEl = root.querySelector(".rec-headline");
    this.subEl = root.querySelector(".rec-sub");
    this.statsEl = root.querySelector(".rec-stats");
    this.formEl = root.querySelector(".rec-form");
    this.labelInput = root.querySelector(".rec-label-input");
    this.startBtn = root.querySelector(".btn-rec-start");
    this.stopBtn = root.querySelector(".btn-rec-stop");
    this.fields = Object.fromEntries([...root.querySelectorAll("[data-f]")].map((el) => [el.dataset.f, el]));

    this.formEl.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this.start();
    });
    this.stopBtn.addEventListener("click", () => this.stop());
    this.render();
  }

  /** Telemetry-driven state (`undefined` = backend without recording support → ignore). */
  setActive(meta) {
    if (meta === undefined) return;
    const next = meta && typeof meta === "object" ? meta : null;
    if (this.hold && performance.now() < this.hold.until) {
      const contradicts = this.hold.active ? next === null : next !== null && next.id === this.hold.id;
      if (contradicts) return;
    }
    this.hold = null;
    const changed = (this.active?.id ?? null) !== (next?.id ?? null);
    this.active = next;
    this.render();
    if (changed && this.onChanged) this.onChanged(next);
  }

  async start() {
    if (this.pending || this.active) return;
    const label = this.labelInput.value.trim();
    this.setPending(true);
    try {
      const res = await apiPostJson("/recordings/start", label ? { label } : {});
      if (res.ok && res.data) {
        this.hold = { until: performance.now() + OPTIMISTIC_HOLD_MS, active: true, id: res.data.id };
        this.active = res.data;
        this.labelInput.value = "";
        showToast(`Recording started ${formatClock(res.data.start_unix_ms)} ${zurichTzAbbrev(res.data.start_unix_ms)}`, "ok");
        if (this.onChanged) this.onChanged(this.active);
      } else {
        showToast(`Could not start recording: ${errorDetail(res)}`, res.status === 409 ? "warn" : "danger", 4200);
      }
    } catch (err) {
      showToast(`Could not start recording: ${err.message || err}`, "danger", 4200);
    } finally {
      this.setPending(false);
    }
  }

  async stop() {
    if (this.pending || !this.active) return;
    this.setPending(true);
    try {
      const res = await apiPostJson("/recordings/stop", {});
      if (res.ok && res.data) {
        this.hold = { until: performance.now() + OPTIMISTIC_HOLD_MS, active: false, id: res.data.id };
        this.active = null;
        showToast(
          `Saved ${recordingTitle(res.data)} · ${formatDuration(res.data.duration_s)} · ${formatCount(res.data.samples)} samples`,
          "ok",
          4200,
        );
        if (this.onChanged) this.onChanged(null);
      } else {
        showToast(`Could not stop recording: ${errorDetail(res)}`, res.status === 409 ? "warn" : "danger", 4200);
        if (res.status === 409) this.setActive(null);
      }
    } catch (err) {
      showToast(`Could not stop recording: ${err.message || err}`, "danger", 4200);
    } finally {
      this.setPending(false);
    }
  }

  setPending(pending) {
    this.pending = pending;
    this.render();
  }

  render() {
    const meta = this.active;
    const isActive = Boolean(meta);
    this.root.dataset.state = isActive ? "active" : "idle";
    this.badgeEl.className = `rec-badge pill mono ${isActive ? "pill-danger pill-pulse" : "pill-neutral"}`;
    this.badgeTextEl.textContent = isActive ? "REC" : "STANDBY";
    this.statsEl.classList.toggle("hidden", !isActive);
    this.formEl.classList.toggle("hidden", isActive);
    this.stopBtn.classList.toggle("hidden", !isActive);
    this.startBtn.disabled = this.pending;
    this.labelInput.disabled = this.pending;
    this.stopBtn.disabled = this.pending;

    if (!isActive) {
      this.headlineEl.textContent = "Record hand PCB data";
      this.subEl.textContent = "Every sample at full rate → CSV, named by Zurich start time";
      return;
    }
    this.headlineEl.textContent = recordingTitle(meta);
    this.subEl.textContent = `Started ${describeStart(meta)}`;
    this.fields.elapsed.textContent = formatElapsed(meta.duration_s);
    this.fields.samples.textContent = formatCount(meta.samples);
    this.fields.dropped.textContent = formatCount(meta.dropped_samples);
    this.fields.dropped.classList.toggle("is-warn", Number(meta.dropped_samples) > 0);
    this.fields.bytes.textContent = formatBytes(meta.bytes);
  }
}

// ============================================================================
// Recordings browser (grouped by Zurich calendar day)
// ============================================================================

export class RecordingsBrowser {
  /** @param {{ root: HTMLElement, onPlot: (meta: object) => void }} opts */
  constructor({ root, onPlot }) {
    this.root = root;
    this.onPlot = onPlot;
    this.recordings = [];
    this.active = null;
    this.selectedId = null;
    this.filter = "";
    this.loaded = false;
    this.lastError = null;
    this.signature = "";
    this.pollTimer = null;
    this.inflight = null;

    root.innerHTML = `
      <div class="panel-header">
        <div class="panel-title-group">
          <span class="panel-dot dot-cyan"></span>
          <h2 class="panel-title">RECORDINGS</h2>
          <span class="pill pill-neutral mono recs-count">0</span>
        </div>
        <div class="panel-controls">
          <button type="button" class="btn btn-ghost btn-xs mono recs-refresh" title="Reload recordings list">↻ REFRESH</button>
        </div>
      </div>
      <input type="search" class="ctrl-input recs-search" spellcheck="false" autocomplete="off"
        placeholder="Filter: label, 2026-12-17, Thursday, 20:37…" aria-label="Filter recordings">
      <div class="recs-tz-note mono">All dates &amp; times Europe/Zurich (CET/CEST, 24 h)</div>
      <div class="recs-list" role="list"></div>`;

    this.countEl = root.querySelector(".recs-count");
    this.listEl = root.querySelector(".recs-list");
    this.searchEl = root.querySelector(".recs-search");
    root.querySelector(".recs-refresh").addEventListener("click", () => this.refresh({ manual: true }));
    this.searchEl.addEventListener("input", () => {
      this.filter = this.searchEl.value.trim().toLowerCase();
      this.render();
    });
    this.listEl.addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-plot-id]");
      if (!btn) return;
      const meta = this.recordings.find((r) => r.id === btn.dataset.plotId);
      if (meta && this.onPlot) this.onPlot(meta);
    });
    this.render();
  }

  startPolling() {
    this.refresh();
    if (this.pollTimer === null) {
      this.pollTimer = window.setInterval(() => this.refresh(), LIST_POLL_MS);
    }
  }

  stopPolling() {
    if (this.pollTimer !== null) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  dispose() {
    this.stopPolling();
  }

  async refresh({ manual = false } = {}) {
    if (this.inflight) return this.inflight;
    this.inflight = (async () => {
      try {
        const data = await apiGetJson("/recordings");
        this.recordings = Array.isArray(data?.recordings) ? data.recordings : [];
        if (data && "active" in data) this.active = data.active || null;
        this.loaded = true;
        this.lastError = null;
        this.render();
        if (manual) showToast(`${this.recordings.length} recordings loaded`, "info", 1600);
      } catch (err) {
        const msg = err.message || String(err);
        if (manual || this.lastError === null) showToast(`Recordings list unavailable: ${msg}`, "danger", 4200);
        this.lastError = msg;
        this.render();
      } finally {
        this.inflight = null;
      }
    })();
    return this.inflight;
  }

  /** Live active recording from telemetry; updates the "recording now" row in place. */
  setActive(meta) {
    if (meta === undefined) return;
    const next = meta || null;
    const sameId = (next?.id ?? null) === (this.active?.id ?? null);
    this.active = next;
    if (sameId && next && this.updateActiveRowInPlace()) return;
    if (!sameId) this.render();
  }

  setSelected(id) {
    this.selectedId = id;
    for (const row of this.listEl.querySelectorAll(".recs-row")) {
      row.classList.toggle("is-selected", row.dataset.id === id);
    }
  }

  matches(meta) {
    if (!this.filter) return true;
    const ms = meta.start_unix_ms;
    const hay = [
      meta.label || "untitled",
      meta.id,
      meta.date || zurichDayKey(ms),
      formatDayLong(ms),
      formatClock(ms),
      zurichTzAbbrev(ms),
    ]
      .join(" ")
      .toLowerCase();
    return this.filter.split(/\s+/).every((term) => hay.includes(term));
  }

  render() {
    const all = this.active ? [this.active, ...this.recordings.filter((r) => r.id !== this.active.id)] : this.recordings;
    const shown = all.filter((r) => this.matches(r));
    this.countEl.textContent = this.filter ? `${shown.length}/${all.length}` : String(all.length);

    let html;
    if (!this.loaded && this.lastError === null) {
      html = `<div class="recs-empty mono">Loading recordings…</div>`;
    } else if (this.lastError !== null && !this.loaded) {
      html = `<div class="recs-empty recs-error mono">Could not load recordings: ${escapeHtml(this.lastError)}</div>`;
    } else if (all.length === 0) {
      html = `<div class="recs-empty"><div class="recs-empty-title mono">NO RECORDINGS YET</div>Press <strong>Start recording</strong> above to capture every hand PCB sample to CSV.</div>`;
    } else if (shown.length === 0) {
      html = `<div class="recs-empty mono">No recordings match “${escapeHtml(this.filter)}”.</div>`;
    } else {
      html = this.renderGroups(shown);
    }

    // Skip DOM churn (and lost hover state) when nothing changed between polls.
    if (html === this.signature) return;
    this.signature = html;
    this.listEl.innerHTML = html;
  }

  renderGroups(list) {
    const groups = new Map();
    for (const meta of list) {
      const key = meta.date || zurichDayKey(meta.start_unix_ms);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(meta);
    }
    const keys = [...groups.keys()].sort().reverse();
    return keys
      .map((key) => {
        const items = groups.get(key).sort((a, b) => b.start_unix_ms - a.start_unix_ms);
        const rel = relativeDayLabel(key);
        const totalS = items.reduce((acc, r) => acc + (Number(r.duration_s) || 0), 0);
        return `
          <div class="recs-day">
            <div class="recs-day-head">
              <span class="recs-day-title">${escapeHtml(formatDayLong(items[0].start_unix_ms))}</span>
              ${rel ? `<span class="recs-day-badge mono">${rel.toUpperCase()}</span>` : ""}
              <span class="recs-day-meta mono">${items.length} × · ${formatDuration(totalS)}</span>
            </div>
            ${items.map((meta) => this.renderRow(meta)).join("")}
          </div>`;
      })
      .join("");
  }

  renderRow(meta) {
    const isActive = Boolean(meta.active) || meta.id === this.active?.id;
    const warnings = [];
    if (Number(meta.dropped_samples) > 0) warnings.push(`<span class="recs-warn">⚠ ${formatCount(meta.dropped_samples)} dropped</span>`);
    if (meta.interrupted) warnings.push(`<span class="recs-warn" title="Server stopped before the recording was closed cleanly">⚠ interrupted</span>`);
    const id = escapeHtml(meta.id);
    const classes = ["recs-row", isActive ? "is-active" : "", meta.id === this.selectedId ? "is-selected" : ""].join(" ");
    return `
      <div class="${classes}" role="listitem" data-id="${id}">
        <div class="recs-row-top">
          <span class="recs-row-time mono">${escapeHtml(describeSpan(meta))}</span>
          <span class="recs-row-dur mono" data-live="duration">${isActive ? formatElapsed(meta.duration_s) : formatDuration(meta.duration_s)}</span>
        </div>
        <div class="recs-row-label${meta.label ? "" : " is-untitled"}" title="${id}">${escapeHtml(recordingTitle(meta))}</div>
        <div class="recs-row-bottom">
          <span class="recs-row-meta mono">
            <span data-live="samples">${formatCount(meta.samples)}</span> samples · <span data-live="bytes">${formatBytes(meta.bytes)}</span>
            ${warnings.join("")}
          </span>
          <span class="recs-row-actions">
            ${
              isActive
                ? `<span class="pill pill-danger pill-pulse mono recs-live-pill"><span class="rec-dot"></span>RECORDING</span>`
                : `<button type="button" class="btn btn-primary btn-xs" data-plot-id="${id}">Plot</button>
                   <a class="btn btn-ghost btn-xs" href="${escapeHtml(csvUrl(meta.id))}" download title="Download ${escapeHtml(meta.csv_file || "CSV")}">CSV</a>`
            }
          </span>
        </div>
      </div>`;
  }

  updateActiveRowInPlace() {
    const meta = this.active;
    const row = [...this.listEl.querySelectorAll(".recs-row.is-active")].find((el) => el.dataset.id === meta.id);
    if (!row) return false;
    const set = (name, text) => {
      const el = row.querySelector(`[data-live="${name}"]`);
      if (el && el.textContent !== text) el.textContent = text;
    };
    set("duration", formatElapsed(meta.duration_s));
    set("samples", formatCount(meta.samples));
    set("bytes", formatBytes(meta.bytes));
    // Keep the cached signature honest so the next poll re-renders cleanly.
    this.signature = "";
    return true;
  }
}

// ============================================================================
// Global header REC indicator (visible from every tab)
// ============================================================================

export class HeaderRecIndicator {
  constructor({ el, onOpen }) {
    this.el = el;
    this.elapsedEl = el?.querySelector("[data-rec-elapsed]") ?? null;
    this.visible = false;
    this._onClick = () => {
      if (onOpen) onOpen();
    };
    this.el?.addEventListener("click", this._onClick);
  }

  update(telemetry) {
    if (!this.el) return;
    const rec = telemetry?.raw?.recording;
    if (rec === undefined) return;
    const show = Boolean(rec);
    if (show !== this.visible) {
      this.visible = show;
      this.el.classList.toggle("hidden", !show);
    }
    if (!show) return;
    const text = formatElapsed(rec.duration_s);
    if (this.elapsedEl && this.elapsedEl.textContent !== text) this.elapsedEl.textContent = text;
    const title = `Recording “${recordingTitle(rec)}” since ${describeStart(rec)} · click to open PLOTS`;
    if (this.el.title !== title) this.el.title = title;
  }

  dispose() {
    this.el?.removeEventListener("click", this._onClick);
  }
}
