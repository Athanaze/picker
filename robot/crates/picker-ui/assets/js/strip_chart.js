// Canvas strip chart used by the PLOTS view for both the live /ws/pcb feed and
// recorded-session review. Data reaches the chart through a "source" object
// exposing `fillColumns(series, tStart, tEnd, width, out)` (decimating into a
// ColumnBuffer of per-pixel-column min/max) and `gapMs` (longest gap that is
// still bridged by a line). Rendering cost is therefore O(plot width) per
// series, no matter how many samples are in the window.

import { formatClock, formatClockHM, zurichOffsetMs } from "/ui/zurich_format.js";

const PAD = { left: 56, right: 12, top: 8, bottom: 20 };
const MONO_FONT = '10px ui-monospace, "JetBrains Mono", "SFMono-Regular", Menlo, Consolas, monospace';
const GRID_COLOR = "rgba(146, 164, 190, 0.09)";
const ZERO_COLOR = "rgba(146, 164, 190, 0.28)";
const AXIS_TEXT = "#6b7f9c";
const TIME_STEPS_MS = [
  1e3, 2e3, 5e3, 10e3, 15e3, 30e3, 60e3, 120e3, 300e3, 600e3, 900e3, 1800e3, 3600e3, 7200e3, 10800e3, 21600e3,
  43200e3,
];
const MIN_TICK_PX = 84;

/** Per-pixel-column min/max/first/last accumulator (NaN = empty column). */
export class ColumnBuffer {
  constructor(width) {
    this.width = width;
    this.min = new Float32Array(width);
    this.max = new Float32Array(width);
    this.first = new Float32Array(width);
    this.last = new Float32Array(width);
  }

  reset() {
    this.min.fill(Number.NaN);
  }

  add(col, lo, hi) {
    if (col < 0 || col >= this.width) return;
    const m = this.min[col];
    if (m !== m) {
      this.min[col] = lo;
      this.max[col] = hi;
      this.first[col] = lo;
      this.last[col] = hi;
      return;
    }
    if (lo < m) this.min[col] = lo;
    if (hi > this.max[col]) this.max[col] = hi;
    this.last[col] = hi;
  }
}

/** Source over a `/recordings/{id}/series` min/max envelope response. */
export class RecordingSeriesSource {
  constructor(data) {
    this.t0 = Number(data.t0_unix_ms) || 0;
    this.tS = Array.isArray(data.t_s) ? data.t_s : [];
    this.channels = data.channels && typeof data.channels === "object" ? data.channels : {};
    const n = this.tS.length;
    const lastS = n > 0 ? Number(this.tS[n - 1]) : 0;
    const bucketS = n > 1 ? (lastS - Number(this.tS[0])) / (n - 1) : 0.1;
    const durationS = Math.max(Number(data.duration_s) || 0, lastS + bucketS, 0.1);
    this.tStart = this.t0;
    this.tEnd = this.t0 + durationS * 1000;
    this.gapMs = Math.max(250, bucketS * 3000);
  }

  fillColumns(series, tStart, tEnd, width, out) {
    out.reset();
    const ch = this.channels[series.rec.key];
    if (!ch || !Array.isArray(ch.min) || !Array.isArray(ch.max) || tEnd <= tStart) return;
    const scale = series.rec.scale;
    const k = width / (tEnd - tStart);
    for (let b = 0; b < this.tS.length; b += 1) {
      const t = this.t0 + this.tS[b] * 1000;
      if (t < tStart || t >= tEnd) continue;
      const lo = ch.min[b];
      const hi = ch.max[b];
      if (typeof lo !== "number" || typeof hi !== "number") continue;
      out.add(Math.floor((t - tStart) * k), lo * scale, hi * scale);
    }
  }

  /** Whole-recording [min, max] of a series in display units, or null. */
  extent(series) {
    const ch = this.channels[series.rec.key];
    if (!ch || !Array.isArray(ch.min)) return null;
    let lo = Infinity;
    let hi = -Infinity;
    for (let b = 0; b < ch.min.length; b += 1) {
      if (typeof ch.min[b] === "number" && ch.min[b] < lo) lo = ch.min[b];
      if (typeof ch.max[b] === "number" && ch.max[b] > hi) hi = ch.max[b];
    }
    if (!(hi >= lo)) return null;
    const s = series.rec.scale;
    return s >= 0 ? [lo * s, hi * s] : [hi * s, lo * s];
  }
}

function niceStep(rough) {
  if (!(rough > 0)) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(rough)));
  const f = rough / exp;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * exp;
}

/** Fewest decimals that print every multiple of `step` exactly (0.25 → 2, 5 → 0). */
function stepDecimals(step) {
  for (let d = 0; d < 3; d += 1) {
    const scaled = step * Math.pow(10, d);
    if (Math.abs(scaled - Math.round(scaled)) < 1e-6) return d;
  }
  return 3;
}

/**
 * One chart card: title, clickable colour legend with live values, and a
 * devicePixelRatio-aware canvas.
 *
 * `group` = { id, title, unit, minSpan, floor?, decimals, series: [{ label, color, live:{key,scale}, rec:{key,scale} }] }
 */
export class StripChart {
  constructor(group, { onResize } = {}) {
    this.group = group;
    this.onResize = onResize;
    this.hiddenSeries = new Set();
    this.yMin = Number.NaN;
    this.yMax = Number.NaN;
    this.cssW = 0;
    this.cssH = 0;
    this.dpr = 1;
    this.sizeDirty = true;
    this.columns = [];

    this.el = document.createElement("section");
    this.el.className = "plot-card";
    this.el.dataset.chart = group.id;
    this.el.innerHTML = `
      <div class="plot-head">
        <span class="plot-title mono">${group.title}</span>
        <span class="plot-unit mono">${group.unit}</span>
        <div class="plot-legend"></div>
      </div>
      <div class="plot-canvas-wrap">
        <canvas class="plot-canvas"></canvas>
        <div class="plot-overlay mono hidden"></div>
      </div>`;
    this.legendEl = this.el.querySelector(".plot-legend");
    this.wrapEl = this.el.querySelector(".plot-canvas-wrap");
    this.canvas = this.el.querySelector("canvas");
    this.overlayEl = this.el.querySelector(".plot-overlay");
    this.ctx = this.canvas.getContext("2d");

    this.legendVals = group.series.map((s, i) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "plot-legend-item";
      item.title = `Show / hide ${s.label}`;
      item.innerHTML = `<span class="plot-swatch" style="background:${s.color}"></span><span class="plot-legend-label">${s.label}</span><span class="plot-legend-val mono">--</span>`;
      item.addEventListener("click", () => {
        if (this.hiddenSeries.has(i)) this.hiddenSeries.delete(i);
        else this.hiddenSeries.add(i);
        item.classList.toggle("is-off", this.hiddenSeries.has(i));
        this.yMin = Number.NaN; // rescale to what is visible
        if (this.onResize) this.onResize();
      });
      this.legendEl.appendChild(item);
      return item.querySelector(".plot-legend-val");
    });

    this.resizeObserver = new ResizeObserver((entries) => {
      const box = entries[entries.length - 1].contentRect;
      if (box.width === this.cssW && box.height === this.cssH) return;
      this.cssW = box.width;
      this.cssH = box.height;
      this.sizeDirty = true;
      if (this.onResize) this.onResize();
    });
    this.resizeObserver.observe(this.wrapEl);
  }

  dispose() {
    this.resizeObserver.disconnect();
  }

  /** Plot-area width in CSS pixels (what callers should request from series endpoints). */
  get plotWidth() {
    return Math.max(0, Math.floor(this.cssW - PAD.left - PAD.right));
  }

  setLegendValues(texts) {
    for (let i = 0; i < this.legendVals.length; i += 1) {
      const text = texts[i] ?? "--";
      if (this.legendVals[i].textContent !== text) this.legendVals[i].textContent = text;
    }
  }

  setOverlay(text) {
    const show = Boolean(text);
    this.overlayEl.classList.toggle("hidden", !show);
    if (show && this.overlayEl.textContent !== text) this.overlayEl.textContent = text;
  }

  resetScale() {
    this.yMin = Number.NaN;
    this.yMax = Number.NaN;
  }

  clear() {
    if (!this.ensureSize()) return;
    this.ctx.setTransform(1, 0, 0, 1, 0, 0);
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  ensureSize() {
    if (this.cssW < 40 || this.cssH < 40) return false;
    const dpr = window.devicePixelRatio || 1;
    if (this.sizeDirty || dpr !== this.dpr) {
      this.dpr = dpr;
      this.canvas.width = Math.round(this.cssW * dpr);
      this.canvas.height = Math.round(this.cssH * dpr);
      const w = this.plotWidth;
      this.columns = this.group.series.map(() => new ColumnBuffer(w));
      this.sizeDirty = false;
    }
    return true;
  }

  /** Renders [tStart, tEnd) (device unix ms) from `source`. `animateY` eases auto-scale shrinking. */
  draw(source, tStart, tEnd, animateY = false) {
    if (!this.ensureSize()) return;
    const { ctx, dpr, cssW, cssH } = this;
    const plotW = this.plotWidth;
    const plotH = cssH - PAD.top - PAD.bottom;
    const series = this.group.series;

    let lo = Infinity;
    let hi = -Infinity;
    for (let i = 0; i < series.length; i += 1) {
      const cols = this.columns[i];
      if (this.hiddenSeries.has(i)) {
        cols.reset();
        continue;
      }
      source.fillColumns(series[i], tStart, tEnd, plotW, cols);
      for (let x = 0; x < plotW; x += 1) {
        const mn = cols.min[x];
        if (mn !== mn) continue;
        if (mn < lo) lo = mn;
        if (cols.max[x] > hi) hi = cols.max[x];
      }
    }
    this.updateRange(lo, hi, animateY);

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);
    ctx.font = MONO_FONT;
    this.drawValueGrid(plotW, plotH);
    this.drawTimeGrid(tStart, tEnd, plotW, plotH);

    ctx.save();
    ctx.beginPath();
    ctx.rect(PAD.left, PAD.top, plotW, plotH);
    ctx.clip();
    const gapCols = Math.max(2, Math.ceil((source.gapMs * plotW) / (tEnd - tStart)));
    for (let i = 0; i < series.length; i += 1) {
      if (!this.hiddenSeries.has(i)) this.drawSeries(this.columns[i], series[i].color, plotW, plotH, gapCols);
    }
    ctx.restore();

    ctx.strokeStyle = "rgba(146, 164, 190, 0.22)";
    ctx.lineWidth = 1;
    ctx.strokeRect(PAD.left + 0.5, PAD.top + 0.5, plotW - 1, plotH - 1);
  }

  updateRange(dataLo, dataHi, animate) {
    const g = this.group;
    let lo = dataLo;
    let hi = dataHi;
    if (!(hi >= lo)) {
      if (Number.isFinite(this.yMin)) return;
      lo = g.floor ?? -g.minSpan / 2;
      hi = lo + g.minSpan;
    }
    if (hi - lo < g.minSpan) {
      const mid = (hi + lo) / 2;
      lo = mid - g.minSpan / 2;
      hi = mid + g.minSpan / 2;
      if (g.floor !== undefined && lo < g.floor && dataLo >= g.floor) {
        hi += g.floor - lo;
        lo = g.floor;
      }
    }
    const pad = (hi - lo) * 0.08;
    lo -= pad;
    hi += pad;

    if (!animate || !Number.isFinite(this.yMin)) {
      this.yMin = lo;
      this.yMax = hi;
      return;
    }
    // Grow instantly so peaks are never clipped; shrink gently to avoid jitter.
    this.yMin = lo < this.yMin ? lo : this.yMin + (lo - this.yMin) * 0.08;
    this.yMax = hi > this.yMax ? hi : this.yMax + (hi - this.yMax) * 0.08;
  }

  yOf(v, plotH) {
    return PAD.top + ((this.yMax - v) * plotH) / (this.yMax - this.yMin);
  }

  drawValueGrid(plotW, plotH) {
    const { ctx } = this;
    const step = niceStep((this.yMax - this.yMin) / Math.max(2, Math.floor(plotH / 34)));
    const decimals = stepDecimals(step);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.lineWidth = 1;
    for (let v = Math.ceil(this.yMin / step) * step; v <= this.yMax; v += step) {
      const y = Math.round(this.yOf(v, plotH)) + 0.5;
      const isZero = Math.abs(v) < step * 1e-6;
      ctx.strokeStyle = isZero ? ZERO_COLOR : GRID_COLOR;
      ctx.beginPath();
      ctx.moveTo(PAD.left, y);
      ctx.lineTo(PAD.left + plotW, y);
      ctx.stroke();
      ctx.fillStyle = AXIS_TEXT;
      ctx.fillText((isZero ? 0 : v).toFixed(decimals), PAD.left - 6, y);
    }
  }

  drawTimeGrid(tStart, tEnd, plotW, plotH) {
    const { ctx } = this;
    const span = tEnd - tStart;
    const step = TIME_STEPS_MS.find((s) => (s * plotW) / span >= MIN_TICK_PX) ?? TIME_STEPS_MS[TIME_STEPS_MS.length - 1];
    const fmt = step >= 60e3 ? formatClockHM : formatClock;
    // Align ticks to Zurich wall-clock multiples (offset is whole hours).
    const off = zurichOffsetMs(tStart);
    const baseY = PAD.top + plotH;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.lineWidth = 1;
    for (let t = Math.ceil((tStart + off) / step) * step - off; t < tEnd; t += step) {
      const x = Math.round(PAD.left + ((t - tStart) * plotW) / span) + 0.5;
      ctx.strokeStyle = GRID_COLOR;
      ctx.beginPath();
      ctx.moveTo(x, PAD.top);
      ctx.lineTo(x, baseY);
      ctx.stroke();
      const label = fmt(t);
      const half = ctx.measureText(label).width / 2;
      if (x - half < PAD.left - 4 || x + half > PAD.left + plotW + PAD.right) continue;
      ctx.fillStyle = AXIS_TEXT;
      ctx.fillText(label, x, baseY + 5);
    }
  }

  drawSeries(cols, color, plotW, plotH, gapCols) {
    const { ctx } = this;
    const { min, max, first, last } = cols;
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.3;
    ctx.lineJoin = "round";
    let penDown = false;
    let gap = 0;
    for (let x = 0; x < plotW; x += 1) {
      const mn = min[x];
      if (mn !== mn) {
        gap += 1;
        if (gap > gapCols) penDown = false;
        continue;
      }
      gap = 0;
      const px = PAD.left + x + 0.5;
      const yFirst = this.yOf(first[x], plotH);
      if (penDown) ctx.lineTo(px, yFirst);
      else {
        ctx.moveTo(px, yFirst);
        penDown = true;
      }
      const mx = max[x];
      if (mx > mn) {
        ctx.lineTo(px, this.yOf(mn, plotH));
        ctx.lineTo(px, this.yOf(mx, plotH));
      }
      ctx.lineTo(px, this.yOf(last[x], plotH));
    }
    ctx.stroke();
  }
}
