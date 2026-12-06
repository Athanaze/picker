// 2-DOF Camera Boom Hardware PWM Control Panel (GPIO12=Pan, GPIO13=Pitch)
// Smooth 10 Hz throttled PAN/PITCH sliders, -10/+10 deg nudges, quick presets,
// live actual vs target degree + PWM pulse readouts, and automatic HTTP 423 lockout.

import { apiPostJson, formatCrashReason, showToast } from "/ui/telemetry_ws.js";

const DEFAULT_PAN_MIN = -90;
const DEFAULT_PAN_MAX = 90;
const DEFAULT_PITCH_MIN = 0;
const DEFAULT_PITCH_MAX = 85;
const NUDGE_DEG = 10;
const THROTTLE_MS = 100; // 10 Hz max slider dispatch rate
const DRAG_SETTLE_MS = 450;

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function fmtSignedDeg(v) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "--°";
  const sign = v >= 0 ? "+" : "";
  return `${sign}${v.toFixed(1)}°`;
}

function fmtDeg(v) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "--°";
  return `${v.toFixed(1)}°`;
}

function fmtPulseUs(us, enabled) {
  if (!enabled || typeof us !== "number" || us <= 0) return "OFF";
  return `${Math.round(us)} µs`;
}

export class CamArmPanel {
  constructor({ onEstopLocked, onCommandSynced } = {}) {
    this.onEstopLocked = onEstopLocked || null;
    this.onCommandSynced = onCommandSynced || null;
    this.locked = false;
    this.connected = false;

    this.elPanel = document.getElementById("cam-arm-panel");
    this.elLed = document.getElementById("cam-arm-led");
    this.elStatePill = document.getElementById("cam-arm-state-pill");
    this.elBackendPill = document.getElementById("cam-arm-backend-pill");
    this.elLockedBanner = document.getElementById("cam-arm-locked-banner");
    this.elLockedDetail = document.getElementById("cam-arm-locked-detail");

    this.elPanActual = document.getElementById("cam-arm-pan-actual");
    this.elPanTarget = document.getElementById("cam-arm-pan-target");
    this.elPanPulse = document.getElementById("cam-arm-pan-pulse");
    this.elPanSlider = document.getElementById("cam-arm-pan-slider");
    this.elPanMinus = document.getElementById("btn-cam-arm-pan-minus");
    this.elPanPlus = document.getElementById("btn-cam-arm-pan-plus");

    this.elPitchActual = document.getElementById("cam-arm-pitch-actual");
    this.elPitchTarget = document.getElementById("cam-arm-pitch-target");
    this.elPitchPulse = document.getElementById("cam-arm-pitch-pulse");
    this.elPitchSlider = document.getElementById("cam-arm-pitch-slider");
    this.elPitchMinus = document.getElementById("btn-cam-arm-pitch-minus");
    this.elPitchPlus = document.getElementById("btn-cam-arm-pitch-plus");

    this.elBtnHome = document.getElementById("btn-cam-arm-home");
    this.elBtnOverhead = document.getElementById("btn-cam-arm-overhead");
    this.elBtnForward = document.getElementById("btn-cam-arm-forward");
    this.elBtnRelax = document.getElementById("btn-cam-arm-relax");

    this.limits = {
      panMin: DEFAULT_PAN_MIN,
      panMax: DEFAULT_PAN_MAX,
      pitchMin: DEFAULT_PITCH_MIN,
      pitchMax: DEFAULT_PITCH_MAX,
    };

    this.current = {
      panDeg: 0,
      pitchDeg: 45,
      targetPanDeg: 0,
      targetPitchDeg: 45,
    };

    this.drag = {
      pan: { active: false, untilMs: 0 },
      pitch: { active: false, untilMs: 0 },
    };

    this.pendingMove = null;
    this.throttleTimer = null;
    this.lastSentAtMs = 0;

    if (this.elPanel) {
      this.bindControls();
    }
  }

  bindControls() {
    this.bindSlider(this.elPanSlider, "pan");
    this.bindSlider(this.elPitchSlider, "pitch");

    this.elPanMinus?.addEventListener("click", () => this.nudge("pan", -NUDGE_DEG));
    this.elPanPlus?.addEventListener("click", () => this.nudge("pan", NUDGE_DEG));
    this.elPitchMinus?.addEventListener("click", () => this.nudge("pitch", -NUDGE_DEG));
    this.elPitchPlus?.addEventListener("click", () => this.nudge("pitch", NUDGE_DEG));

    this.elBtnHome?.addEventListener("click", () => this.sendPreset("/cam-arm/home", {}, "Camera boom -> Home (0°, 45°)"));
    this.elBtnOverhead?.addEventListener("click", () =>
      this.sendMoveNow(0, 75, "Camera boom -> Overhead (0°, 75°)")
    );
    this.elBtnForward?.addEventListener("click", () =>
      this.sendMoveNow(0, 20, "Camera boom -> Forward (0°, 20°)")
    );
    this.elBtnRelax?.addEventListener("click", () =>
      this.sendPreset("/cam-arm/relax", {}, "Camera boom PWM relaxed (enable=0)")
    );
  }

  bindSlider(sliderEl, axis) {
    if (!sliderEl) return;
    const state = this.drag[axis];
    sliderEl.addEventListener("pointerdown", () => {
      state.active = true;
    });
    const finishDrag = () => {
      if (state.active) {
        state.active = false;
        state.untilMs = performance.now() + DRAG_SETTLE_MS;
      }
    };
    sliderEl.addEventListener("pointerup", finishDrag);
    sliderEl.addEventListener("pointercancel", finishDrag);
    sliderEl.addEventListener("change", finishDrag);

    sliderEl.addEventListener("input", () => {
      const val = Number(sliderEl.value);
      if (!Number.isFinite(val)) return;
      if (axis === "pan") {
        this.current.targetPanDeg = clamp(val, this.limits.panMin, this.limits.panMax);
        if (this.elPanTarget) this.elPanTarget.textContent = fmtSignedDeg(this.current.targetPanDeg);
      } else {
        this.current.targetPitchDeg = clamp(val, this.limits.pitchMin, this.limits.pitchMax);
        if (this.elPitchTarget) this.elPitchTarget.textContent = fmtDeg(this.current.targetPitchDeg);
      }
      this.queueMove(this.current.targetPanDeg, this.current.targetPitchDeg);
    });
  }

  nudge(axis, deltaDeg) {
    if (this.locked || !this.connected) return;
    if (axis === "pan") {
      const next = clamp(
        Math.round(this.current.targetPanDeg + deltaDeg),
        this.limits.panMin,
        this.limits.panMax
      );
      this.current.targetPanDeg = next;
      if (this.elPanSlider) this.elPanSlider.value = String(next);
      if (this.elPanTarget) this.elPanTarget.textContent = fmtSignedDeg(next);
      this.drag.pan.untilMs = performance.now() + DRAG_SETTLE_MS;
    } else {
      const next = clamp(
        Math.round(this.current.targetPitchDeg + deltaDeg),
        this.limits.pitchMin,
        this.limits.pitchMax
      );
      this.current.targetPitchDeg = next;
      if (this.elPitchSlider) this.elPitchSlider.value = String(next);
      if (this.elPitchTarget) this.elPitchTarget.textContent = fmtDeg(next);
      this.drag.pitch.untilMs = performance.now() + DRAG_SETTLE_MS;
    }
    this.sendMoveNow(this.current.targetPanDeg, this.current.targetPitchDeg);
  }

  queueMove(panDeg, pitchDeg) {
    if (this.locked || !this.connected) return;
    this.pendingMove = { pan_deg: panDeg, pitch_deg: pitchDeg };
    const now = performance.now();
    const waitMs = Math.max(0, THROTTLE_MS - (now - this.lastSentAtMs));
    if (waitMs === 0 && this.throttleTimer === null) {
      this.flushMove();
    } else if (this.throttleTimer === null) {
      this.throttleTimer = window.setTimeout(() => {
        this.throttleTimer = null;
        this.flushMove();
      }, waitMs);
    }
  }

  async flushMove() {
    if (!this.pendingMove || this.locked || !this.connected) return;
    const payload = this.pendingMove;
    this.pendingMove = null;
    this.lastSentAtMs = performance.now();
    await this.dispatch("/cam-arm/move", payload, null);
  }

  async sendMoveNow(panDeg, pitchDeg, toastMsg = null) {
    this.pendingMove = null;
    if (this.throttleTimer !== null) {
      window.clearTimeout(this.throttleTimer);
      this.throttleTimer = null;
    }
    const pan = clamp(panDeg, this.limits.panMin, this.limits.panMax);
    const pitch = clamp(pitchDeg, this.limits.pitchMin, this.limits.pitchMax);
    this.current.targetPanDeg = pan;
    this.current.targetPitchDeg = pitch;
    if (this.elPanSlider) this.elPanSlider.value = String(Math.round(pan));
    if (this.elPitchSlider) this.elPitchSlider.value = String(Math.round(pitch));
    this.drag.pan.untilMs = performance.now() + DRAG_SETTLE_MS;
    this.drag.pitch.untilMs = performance.now() + DRAG_SETTLE_MS;
    this.lastSentAtMs = performance.now();
    await this.dispatch("/cam-arm/move", { pan_deg: pan, pitch_deg: pitch }, toastMsg);
  }

  async sendPreset(path, payload, toastMsg) {
    this.pendingMove = null;
    if (this.throttleTimer !== null) {
      window.clearTimeout(this.throttleTimer);
      this.throttleTimer = null;
    }
    await this.dispatch(path, payload, toastMsg);
  }

  async dispatch(path, payload, toastMsg) {
    try {
      const res = await apiPostJson(path, payload);
      if (res.status === 423) {
        const crash = res.data?.crash || null;
        this.setLocked(true, crash);
        showToast("Camera boom motion blocked (HTTP 423 E-STOP latched)", "danger");
        if (this.onEstopLocked) this.onEstopLocked(crash);
        return;
      }
      if (!res.ok) {
        const detail = res.data?.detail || res.data?.error || `HTTP ${res.status}`;
        showToast(`Camera boom error: ${detail}`, "warn");
        return;
      }
      if (res.data?.cam_arm) {
        this.applyStatus(res.data.cam_arm);
      }
      if (toastMsg) {
        showToast(toastMsg, "ok", 2000);
      }
      if (this.onCommandSynced) {
        this.onCommandSynced();
      }
    } catch (err) {
      showToast(`Camera boom request failed: ${err?.message || err}`, "warn");
    }
  }

  setLocked(latched, crash = null) {
    this.locked = Boolean(latched);
    if (!this.elPanel) return;
    this.elPanel.classList.toggle("is-locked", this.locked);
    if (this.elLockedBanner) {
      this.elLockedBanner.classList.toggle("hidden", !this.locked);
    }
    if (this.elLockedDetail && crash?.reason) {
      this.elLockedDetail.textContent = `E-STOP (${formatCrashReason(crash.reason)}) — PWM relaxed & motion locked.`;
    }
    this.syncDisabledState();
  }

  syncDisabledState() {
    if (!this.elPanel) return;
    const disableMotion = this.locked || !this.connected;
    const ctrls = this.elPanel.querySelectorAll('[data-cam-arm-motion="true"]');
    for (const el of ctrls) {
      el.disabled = disableMotion;
    }
    if (this.elBtnRelax) {
      this.elBtnRelax.disabled = !this.connected;
    }
  }

  update(telemetry) {
    if (!this.elPanel || !telemetry) return;
    this.setLocked(Boolean(telemetry.estop?.latched), telemetry.estop?.lastCrash || null);
    if (telemetry.camArm) {
      this.applyStatus(telemetry.camArm);
    }
  }

  applyStatus(cam) {
    if (!cam || !this.elPanel) return;
    const connected = Boolean(cam.connected);
    const enabled = Boolean(cam.enabled);
    const backend = String(cam.backend || "disabled");
    const isMock = backend.toLowerCase() === "mock";
    const isSysfs = backend.toLowerCase().startsWith("sysfs:");

    this.connected = connected;
    this.limits.panMin = typeof cam.panMinDeg === "number" ? cam.panMinDeg : (cam.pan_min_deg ?? DEFAULT_PAN_MIN);
    this.limits.panMax = typeof cam.panMaxDeg === "number" ? cam.panMaxDeg : (cam.pan_max_deg ?? DEFAULT_PAN_MAX);
    this.limits.pitchMin = typeof cam.pitchMinDeg === "number" ? cam.pitchMinDeg : (cam.pitch_min_deg ?? DEFAULT_PITCH_MIN);
    this.limits.pitchMax = typeof cam.pitchMaxDeg === "number" ? cam.pitchMaxDeg : (cam.pitch_max_deg ?? DEFAULT_PITCH_MAX);

    const panDeg = cam.panDeg ?? cam.pan_deg ?? 0;
    const pitchDeg = cam.pitchDeg ?? cam.pitch_deg ?? 45;
    const targetPanDeg = cam.targetPanDeg ?? cam.target_pan_deg ?? panDeg;
    const targetPitchDeg = cam.targetPitchDeg ?? cam.target_pitch_deg ?? pitchDeg;
    const panPulseUs = cam.panPulseUs ?? cam.pan_pulse_us ?? 0;
    const pitchPulseUs = cam.pitchPulseUs ?? cam.pitch_pulse_us ?? 0;

    this.current.panDeg = panDeg;
    this.current.pitchDeg = pitchDeg;

    // LED & status badge (PWM READY / ACTIVE / RELAXED / MOCK)
    if (this.elLed) {
      this.elLed.className = `panel-dot ${
        !connected ? "dot-neutral" : enabled ? "dot-ok" : "dot-warn"
      }`;
    }
    if (this.elStatePill) {
      if (!connected) {
        this.elStatePill.textContent = "OFFLINE";
        this.elStatePill.className = "pill pill-neutral mono";
      } else if (enabled) {
        this.elStatePill.textContent = "ACTIVE";
        this.elStatePill.className = "pill pill-ok mono";
      } else {
        this.elStatePill.textContent = "RELAXED";
        this.elStatePill.className = "pill pill-warn mono";
      }
    }
    if (this.elBackendPill) {
      if (isMock) {
        this.elBackendPill.textContent = "MOCK";
        this.elBackendPill.className = "pill pill-warn mono";
      } else if (connected && isSysfs) {
        this.elBackendPill.textContent = "PWM READY";
        this.elBackendPill.className = "pill pill-cyan mono";
      } else if (connected) {
        this.elBackendPill.textContent = backend.toUpperCase();
        this.elBackendPill.className = "pill pill-cyan mono";
      } else {
        this.elBackendPill.textContent = "DISABLED";
        this.elBackendPill.className = "pill pill-neutral mono";
      }
      this.elBackendPill.title = `Backend: ${backend}`;
    }

    if (this.elPanActual) this.elPanActual.textContent = fmtSignedDeg(panDeg);
    if (this.elPitchActual) this.elPitchActual.textContent = fmtDeg(pitchDeg);
    if (this.elPanPulse) this.elPanPulse.textContent = fmtPulseUs(panPulseUs, enabled);
    if (this.elPitchPulse) this.elPitchPulse.textContent = fmtPulseUs(pitchPulseUs, enabled);

    const now = performance.now();
    if (!this.drag.pan.active && now >= this.drag.pan.untilMs) {
      this.current.targetPanDeg = targetPanDeg;
      if (this.elPanTarget) this.elPanTarget.textContent = fmtSignedDeg(targetPanDeg);
      if (this.elPanSlider) {
        this.elPanSlider.min = String(this.limits.panMin);
        this.elPanSlider.max = String(this.limits.panMax);
        this.elPanSlider.value = String(Math.round(targetPanDeg));
      }
    }
    if (!this.drag.pitch.active && now >= this.drag.pitch.untilMs) {
      this.current.targetPitchDeg = targetPitchDeg;
      if (this.elPitchTarget) this.elPitchTarget.textContent = fmtDeg(targetPitchDeg);
      if (this.elPitchSlider) {
        this.elPitchSlider.min = String(this.limits.pitchMin);
        this.elPitchSlider.max = String(this.limits.pitchMax);
        this.elPitchSlider.value = String(Math.round(targetPitchDeg));
      }
    }

    this.syncDisabledState();
  }

  dispose() {
    if (this.throttleTimer !== null) {
      window.clearTimeout(this.throttleTimer);
      this.throttleTimer = null;
    }
  }
}
