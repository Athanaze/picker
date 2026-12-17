// Europe/Zurich wall-clock formatting shared by the PLOTS view, the recordings
// browser and the header REC indicator. Every user-visible date/time in those
// modules goes through here so the whole UI speaks one time zone (CET/CEST),
// regardless of the browser's own locale or zone.
//
// Intl formatters are expensive to construct, so they are built once. The UTC
// offset is derived from Intl and cached per UTC hour (Swiss DST switches on
// whole UTC hours), which lets hot paths such as chart axis labels format
// clock times with plain arithmetic instead of an Intl call per label.

export const ZURICH_TZ = "Europe/Zurich";

const LOCALE = "en-GB";
const HOUR_MS = 3_600_000;
const DAY_MS = 86_400_000;
const CACHE_LIMIT = 512;

const PARTS_FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: ZURICH_TZ,
  hourCycle: "h23",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
const TZ_NAME_FMT = new Intl.DateTimeFormat(LOCALE, {
  timeZone: ZURICH_TZ,
  hourCycle: "h23",
  hour: "2-digit",
  timeZoneName: "short",
});
const DAY_LONG_FMT = new Intl.DateTimeFormat(LOCALE, {
  timeZone: ZURICH_TZ,
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});
const DAY_SHORT_FMT = new Intl.DateTimeFormat(LOCALE, {
  timeZone: ZURICH_TZ,
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
});
const COUNT_FMT = new Intl.NumberFormat(LOCALE);

const offsetCache = new Map();
const abbrevCache = new Map();

function cachePut(cache, key, value) {
  if (cache.size >= CACHE_LIMIT) cache.clear();
  cache.set(key, value);
  return value;
}

/** Europe/Zurich UTC offset in milliseconds at the given instant (+1 h CET, +2 h CEST). */
export function zurichOffsetMs(unixMs) {
  const hourKey = Math.floor(unixMs / HOUR_MS);
  const cached = offsetCache.get(hourKey);
  if (cached !== undefined) return cached;

  const probe = hourKey * HOUR_MS;
  const p = {};
  for (const part of PARTS_FMT.formatToParts(new Date(probe))) p[part.type] = part.value;
  const hour = Number(p.hour) % 24; // older engines emit "24" at midnight
  const asUtc = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day), hour, Number(p.minute), Number(p.second));
  const offset = Number.isFinite(asUtc) ? asUtc - probe : HOUR_MS;
  return cachePut(offsetCache, hourKey, offset);
}

/** Date whose getUTC* fields read as Zurich wall-clock fields. */
function zurichFields(unixMs) {
  return new Date(unixMs + zurichOffsetMs(unixMs));
}

function pad2(n) {
  return n < 10 ? `0${n}` : String(n);
}

/** "20:37:10" in Zurich time (24 h). */
export function formatClock(unixMs) {
  if (!Number.isFinite(unixMs)) return "--:--:--";
  const d = zurichFields(unixMs);
  return `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}:${pad2(d.getUTCSeconds())}`;
}

/** "20:37" in Zurich time (24 h). */
export function formatClockHM(unixMs) {
  if (!Number.isFinite(unixMs)) return "--:--";
  const d = zurichFields(unixMs);
  return `${pad2(d.getUTCHours())}:${pad2(d.getUTCMinutes())}`;
}

/** Zurich calendar day as "YYYY-MM-DD" (sortable, matches the backend's `date` field). */
export function zurichDayKey(unixMs) {
  return zurichFields(unixMs).toISOString().slice(0, 10);
}

/** Calendar arithmetic on a "YYYY-MM-DD" key (DST-safe: works on dates, not instants). */
export function shiftDayKey(dayKey, deltaDays) {
  const [y, m, d] = dayKey.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d) + deltaDays * DAY_MS).toISOString().slice(0, 10);
}

/** "CET" / "CEST" for the given instant. */
export function zurichTzAbbrev(unixMs) {
  const hourKey = Math.floor(unixMs / HOUR_MS);
  const cached = abbrevCache.get(hourKey);
  if (cached !== undefined) return cached;

  let name = TZ_NAME_FMT.formatToParts(new Date(hourKey * HOUR_MS)).find((p) => p.type === "timeZoneName")?.value || "";
  if (!/^[A-Z]{3,5}$/.test(name)) {
    // Some engines answer "GMT+1"; Zurich only ever observes CET or CEST.
    const offsetH = zurichOffsetMs(unixMs) / HOUR_MS;
    name = offsetH === 2 ? "CEST" : offsetH === 1 ? "CET" : `UTC${offsetH >= 0 ? "+" : ""}${offsetH}`;
  }
  return cachePut(abbrevCache, hourKey, name);
}

/** "Thursday 17 December 2026". */
export function formatDayLong(unixMs) {
  return DAY_LONG_FMT.format(unixMs).replace(",", "");
}

/** "Thu 17 Dec 2026". */
export function formatDayShort(unixMs) {
  return DAY_SHORT_FMT.format(unixMs).replace(",", "");
}

/** "Today" / "Yesterday" / null relative to the browser's current instant, in Zurich days. */
export function relativeDayLabel(dayKey, nowMs = Date.now()) {
  const today = zurichDayKey(nowMs);
  if (dayKey === today) return "Today";
  if (dayKey === shiftDayKey(today, -1)) return "Yesterday";
  return null;
}

/** Elapsed seconds as "HH:MM:SS" (hours keep growing past 99). */
export function formatElapsed(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${pad2(Math.floor(s / 3600))}:${pad2(Math.floor((s % 3600) / 60))}:${pad2(s % 60)}`;
}

/** Compact human duration: "42.1 s", "3 min 52 s", "1 h 02 min". */
export function formatDuration(seconds) {
  const s = Math.max(0, Number(seconds) || 0);
  if (s < 60) return `${s.toFixed(s < 10 ? 2 : 1)} s`;
  const whole = Math.floor(s);
  if (whole < 3600) return `${Math.floor(whole / 60)} min ${pad2(whole % 60)} s`;
  return `${Math.floor(whole / 3600)} h ${pad2(Math.floor((whole % 3600) / 60))} min`;
}

export function formatBytes(bytes) {
  const b = Math.max(0, Number(bytes) || 0);
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(b < 10 * 1024 ? 1 : 0)} KB`;
  if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
  return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

/** "115,000". */
export function formatCount(n) {
  return COUNT_FMT.format(Math.round(Number(n) || 0));
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}
