// Top Safety & Pi 3B Health Header, Hardware E-STOP Banner, Clear E-STOP Dialog,
// Raspberry Pi throttle/undervoltage decoder, and guarded keyboard shortcuts.

import { apiPostJson, formatCrashReason, showToast } from "/ui/telemetry_ws.js";

const DEFAULT_CLEAR_HINT = "HUMAN_CLEAR_OK";

function formatUptime(uptimeUs) {
  if (!Number.isFinite(uptimeUs) || uptimeUs <= 0) return "UP --:--:--";
  const totalSec = Math.floor(uptimeUs / 1_000_000);
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  return `UP ${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function decodePiThrottle(bits, hexStr) {
  if (bits === null || bits === undefined || !Number.isFinite(bits)) {
    return { level: "neutral", label: "PWR --", detail: "Pi power telemetry unavailable" };
  }
  const hex = hexStr || `0x${bits.toString(16)}`;
  const activeFlags = [];
  const stickyFlags = [];

  if (bits & 0x00001) activeFlags.push("Undervoltage NOW");
  if (bits & 0x00002) activeFlags.push("ARM Freq Capped NOW");
  if (bits & 0x00004) activeFlags.push("CPU Throttled NOW");
  if (bits & 0x00008) activeFlags.push("Soft Temp Limit NOW");

  if (bits & 0x10000) stickyFlags.push("Undervoltage occurred");
  if (bits & 0x20000) stickyFlags.push("ARM Freq Cap occurred");
  if (bits & 0x40000) stickyFlags.push("Throttling occurred");
  if (bits & 0x80000) stickyFlags.push("Soft Temp Limit occurred");

  if (activeFlags.length > 0) {
    const shortTag =
      (bits & 0x1) && (bits & 0x4)
        ? "UNDERVOLT + THROTTLED"
        : bits & 0x1
          ? "UNDERVOLT ACTIVE"
          : bits & 0x4
            ? "THROTTLED ACTIVE"
            : "PWR LIMIT ACTIVE";
    return {
      level: "danger",
      label: `${shortTag} (${hex})`,
      detail: [...activeFlags, ...stickyFlags].join(" | "),
    };
  }
  if (stickyFlags.length > 0) {
    const shortTag = bits & 0x10000 ? "PAST UNDERVOLT" : "PAST THROTTLE";
    return {
      level: "warn",
      label: `${shortTag} (${hex})`,
      detail: stickyFlags.join(" | "),
    };
  }
  return {
    level: "ok",
    label: `PWR OK (${hex})`,
    detail: "No undervoltage or thermal throttling detected",
  };
}

function isEditableElement(el) {
  if (!el) return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (el.isContentEditable) return true;
  return false;
}

export class SafetyBar {
  constructor({ onEstopChanged }) {
    this.onEstopChanged = onEstopChanged;
    this.estopLatched = false;
    this.hotkeyEnabled = true;
    this.lastSafety = null;

    this.elModePill = document.getElementById("hdr-mode-pill");
    this.elUptime = document.getElementById("hdr-uptime");
    this.elHost = document.getElementById("sys-hostname");
    this.elRam = document.getElementById("sys-ram");
    this.elCpu = document.getElementById("sys-cpu");
    this.elTemp = document.getElementById("sys-temp");
    this.elThrottle = document.getElementById("sys-throttle-pill");

    this.elWsPill = document.getElementById("ws-status-pill");
    this.elWsText = document.getElementById("ws-status-text");
    this.elBtnHotkey = document.getElementById("btn-hotkey-guard");
    this.elBtnEstop = document.getElementById("btn-estop");

    this.elBanner = document.getElementById("estop-banner");
    this.elReason = document.getElementById("estop-reason");
    this.elLatency = document.getElementById("estop-latency");
    this.elCrashes = document.getElementById("estop-crashes");
    this.elBlocked = document.getElementById("estop-blocked");
    this.elBtnOpenClear = document.getElementById("btn-open-clear-estop");

    this.elModal = document.getElementById("estop-clear-modal");
    this.elModalReason = document.getElementById("clear-modal-reason");
    this.elClearForm = document.getElementById("estop-clear-form");
    this.elClearInput = document.getElementById("estop-clear-token");
    this.elClearError = document.getElementById("estop-clear-error");
    this.elBtnFillHint = document.getElementById("btn-fill-token-hint");
    this.elBtnCloseModal = document.getElementById("btn-close-clear-modal");
    this.elBtnCancelClear = document.getElementById("btn-cancel-clear");
    this.elBtnConfirmClear = document.getElementById("btn-confirm-clear");

    this.bindEvents();
  }

  bindEvents() {
    this.elBtnEstop.addEventListener("click", () => {
      this.triggerEstop("button");
    });

    this.elBtnHotkey.addEventListener("click", () => {
      this.hotkeyEnabled = !this.hotkeyEnabled;
      this.elBtnHotkey.setAttribute("aria-pressed", String(this.hotkeyEnabled));
      this.elBtnHotkey.textContent = this.hotkeyEnabled ? "KEY: ON" : "KEY: OFF";
      showToast(
        this.hotkeyEnabled
          ? "E-STOP keyboard shortcut armed (Esc / Space)"
          : "E-STOP keyboard shortcut paused",
        "info",
        2000
      );
    });

    this.elBtnOpenClear.addEventListener("click", () => this.openClearModal());
    this.elBtnCloseModal.addEventListener("click", () => this.closeClearModal());
    this.elBtnCancelClear.addEventListener("click", () => this.closeClearModal());
    this.elModal.addEventListener("click", (ev) => {
      if (ev.target === this.elModal) this.closeClearModal();
    });

    this.elBtnFillHint.addEventListener("click", () => {
      this.elClearInput.value = DEFAULT_CLEAR_HINT;
      this.elClearInput.focus();
    });

    this.elClearForm.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this.submitClearEstop();
    });

    this._onKeyDown = (ev) => {
      // Escape closes Clear E-STOP dialog if open.
      if (!this.elModal.classList.contains("hidden")) {
        if (ev.key === "Escape") {
          ev.preventDefault();
          this.closeClearModal();
        }
        return;
      }

      if (!this.hotkeyEnabled || ev.repeat || ev.ctrlKey || ev.altKey || ev.metaKey) {
        return;
      }

      const active = document.activeElement;
      if (ev.key === "Escape") {
        if (isEditableElement(active)) {
          active.blur();
          return;
        }
        ev.preventDefault();
        this.triggerEstop("Escape hotkey");
        return;
      }

      if (ev.code === "Space" || ev.key === " ") {
        // Guard: never hijack Space while typing, choosing selects, or pressing focused buttons/sliders.
        if (
          isEditableElement(active) ||
          (active && (active.tagName === "BUTTON" || active.tagName === "A"))
        ) {
          return;
        }
        ev.preventDefault();
        this.triggerEstop("Space hotkey");
      }
    };
    window.addEventListener("keydown", this._onKeyDown);
  }

  async triggerEstop(source) {
    this.elBtnEstop.disabled = true;
    try {
      const res = await apiPostJson("/estop", {});
      if (res.ok && res.data) {
        const crash = res.data.crash || null;
        this.applyEstopView({
          latched: true,
          reason: crash?.reason ?? "ManualOperator",
          latencyUs: crash?.latency_us ?? null,
          crashCount: (this.lastSafety?.crashCount ?? 0) + 1,
          blockedLlmActions: this.lastSafety?.blockedLlmActions ?? 0,
        });
        const latLabel =
          typeof crash?.latency_us === "number" ? ` in ${crash.latency_us} µs` : "";
        showToast(`HARDWARE E-STOP LATCHED (${source})${latLabel}`, "danger", 4000);
        if (this.onEstopChanged) this.onEstopChanged(true, crash);
      } else {
        showToast(`E-STOP request failed (HTTP ${res.status})`, "danger", 3500);
      }
    } catch (err) {
      showToast(`E-STOP network error: ${err.message}`, "danger", 3500);
    } finally {
      this.elBtnEstop.disabled = false;
    }
  }

  openClearModal() {
    this.elClearError.classList.add("hidden");
    this.elClearError.textContent = "";
    this.elClearInput.value = "";
    const reasonText = formatCrashReason(this.lastSafety?.reason);
    const latText =
      typeof this.lastSafety?.latencyUs === "number"
        ? ` (${this.lastSafety.latencyUs} µs)`
        : "";
    this.elModalReason.textContent = `Latched reason: ${reasonText}${latText}`;
    this.elModal.classList.remove("hidden");
    window.setTimeout(() => this.elClearInput.focus(), 20);
  }

  closeClearModal() {
    this.elModal.classList.add("hidden");
  }

  async submitClearEstop() {
    const token = this.elClearInput.value.trim();
    if (!token) {
      this.elClearError.textContent = "Confirmation token is required.";
      this.elClearError.classList.remove("hidden");
      return;
    }
    this.elBtnConfirmClear.disabled = true;
    this.elClearError.classList.add("hidden");

    try {
      const res = await apiPostJson("/estop/clear", { confirm_token: token });
      if (res.ok) {
        this.closeClearModal();
        this.applyEstopView({
          ...(this.lastSafety || {}),
          latched: false,
        });
        showToast("E-STOP cleared — motion safety gate re-armed", "ok", 3200);
        if (this.onEstopChanged) this.onEstopChanged(false, null);
      } else {
        const detail = res.data?.detail || res.data?.error || `HTTP ${res.status}`;
        this.elClearError.textContent = `Clear rejected: ${detail}`;
        this.elClearError.classList.remove("hidden");
      }
    } catch (err) {
      this.elClearError.textContent = `Network error: ${err.message}`;
      this.elClearError.classList.remove("hidden");
    } finally {
      this.elBtnConfirmClear.disabled = false;
    }
  }

  updateWsStatus({ state, hz }) {
    if (state === "connected") {
      this.elWsPill.className = "pill pill-ok mono";
      this.elWsText.textContent = hz > 0.5 ? `CONNECTED ${hz.toFixed(0)}Hz` : "CONNECTED";
    } else {
      this.elWsPill.className = "pill pill-warn mono";
      this.elWsText.textContent = "RECONNECTING";
    }
  }

  applyEstopView(estop) {
    this.lastSafety = estop;
    this.estopLatched = Boolean(estop.latched);
    if (this.estopLatched) {
      this.elBanner.classList.remove("hidden");
      this.elReason.textContent = `REASON: ${formatCrashReason(estop.reason)}`;
      this.elLatency.textContent =
        typeof estop.latencyUs === "number"
          ? `LATENCY ${estop.latencyUs} µs`
          : "LATENCY <1000 µs";
      this.elCrashes.textContent = `TRIPS: ${estop.crashCount ?? 0}`;
      this.elBlocked.textContent = `BLOCKED LLM: ${estop.blockedLlmActions ?? 0}`;
    } else {
      this.elBanner.classList.add("hidden");
    }
  }

  update(telemetry) {
    // Mode & Uptime
    const isMock = telemetry.mode === "mock";
    this.elModePill.textContent = isMock ? "MOCK" : "HARDWARE";
    this.elModePill.className = `pill ${isMock ? "pill-warn" : "pill-cyan"} mono`;
    this.elUptime.textContent = formatUptime(telemetry.uptimeUs);

    // Pi 3B System Telemetry Strip
    const sys = telemetry.sys;
    if (sys) {
      this.elHost.textContent = sys.hostname || "--";
      if (typeof sys.ramUsedMb === "number" && typeof sys.ramTotalMb === "number") {
        this.elRam.textContent = `${Math.round(sys.ramUsedMb)}/${Math.round(sys.ramTotalMb)} MB`;
      } else {
        this.elRam.textContent = "--/-- MB";
      }
      this.elCpu.textContent =
        typeof sys.cpuPct === "number" ? `${sys.cpuPct.toFixed(0)}%` : "--%";
      this.elTemp.textContent =
        typeof sys.cpuTempC === "number" ? `${sys.cpuTempC.toFixed(1)}°C` : "--°C";

      const th = decodePiThrottle(sys.throttledBits, sys.throttledHex);
      this.elThrottle.textContent = th.label;
      this.elThrottle.title = th.detail;
      this.elThrottle.className =
        th.level === "danger"
          ? "pill pill-danger pill-pulse mono"
          : th.level === "warn"
            ? "pill pill-warn mono"
            : th.level === "ok"
              ? "pill pill-ok mono"
              : "pill pill-neutral mono";
    }

    // Safety / E-STOP Banner
    this.applyEstopView(telemetry.estop);
  }

  dispose() {
    window.removeEventListener("keydown", this._onKeyDown);
  }
}
