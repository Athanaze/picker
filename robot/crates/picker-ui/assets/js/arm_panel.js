// 6-DOF SO-101 Arm Control Panel
// Smooth 10 Hz throttled MoveArmTicks sliders, +/-5 deg step buttons, presets,
// torque controls, live servo telemetry, and automatic HTTP 423 E-STOP lockout.

import { apiPostJson, formatCrashReason, showToast } from "/ui/telemetry_ws.js";

const JOINT_NAMES = [
  "shoulder_pan",
  "shoulder_lift",
  "elbow_flex",
  "wrist_flex",
  "wrist_roll",
  "gripper",
];

const DEFAULT_MIN_TICKS = 350;
const DEFAULT_MAX_TICKS = 3750;
const STEP_5_DEG_TICKS = Math.round((5 * 4096) / 360); // 57 ticks ~= 5.01 deg
const THROTTLE_MS = 100; // 10 Hz max command dispatch rate
const DRAG_SETTLE_MS = 400;

function ticksToDeg(ticks) {
  return ((ticks - 2048) * 360) / 4096;
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function normalizeJoint(armHand, index) {
  const newJoints = Array.isArray(armHand?.arm_joints) ? armHand.arm_joints : null;
  const legacyJoints = Array.isArray(armHand?.arm) ? armHand.arm : null;
  const j = newJoints ? newJoints[index] : legacyJoints ? legacyJoints[index] : null;

  if (!j) {
    return {
      id: index + 1,
      name: JOINT_NAMES[index],
      posTicks: 2048,
      deg: 0,
      load: 0,
      currentMa: null,
      voltageV: null,
      tempC: null,
      status: 0,
      torqueEnabled: false,
      minTicks: DEFAULT_MIN_TICKS,
      maxTicks: DEFAULT_MAX_TICKS,
      valid: false,
    };
  }

  const posTicks = j.pos_ticks ?? j.position_ticks ?? 2048;
  const deg =
    typeof j.deg === "number"
      ? j.deg
      : typeof j.rad === "number"
        ? (j.rad * 180) / Math.PI
        : typeof j.position_rad === "number"
          ? (j.position_rad * 180) / Math.PI
          : ticksToDeg(posTicks);
  const load = j.load ?? j.load_raw ?? 0;
  const currentMa = typeof j.current_ma === "number" ? j.current_ma : null;
  const voltageV =
    typeof j.voltage_v === "number"
      ? j.voltage_v
      : typeof j.voltage_dv === "number"
        ? j.voltage_dv / 10
        : null;
  const tempC = typeof j.temp_c === "number" ? j.temp_c : null;
  const status = j.status ?? 0;
  const minTicks =
    typeof j.min_ticks === "number" && j.min_ticks < (j.max_ticks ?? 4095)
      ? Math.max(0, j.min_ticks)
      : DEFAULT_MIN_TICKS;
  const maxTicks =
    typeof j.max_ticks === "number" && j.max_ticks > minTicks
      ? Math.min(4095, j.max_ticks)
      : DEFAULT_MAX_TICKS;

  return {
    id: j.id ?? index + 1,
    name: JOINT_NAMES[index],
    posTicks,
    deg,
    load,
    currentMa,
    voltageV,
    tempC,
    status,
    torqueEnabled: Boolean(j.torque_enabled),
    minTicks,
    maxTicks,
    valid: Boolean(j.valid ?? j.online ?? false),
  };
}

export class ArmPanel {
  constructor({ onEstopLocked }) {
    this.onEstopLocked = onEstopLocked;
    this.locked = false;

    this.elPanel = document.getElementById("arm-panel");
    this.elLed = document.getElementById("arm-led");
    this.elConnPill = document.getElementById("arm-conn-pill");
    this.elTorquePill = document.getElementById("arm-torque-pill");
    this.elBusVolt = document.getElementById("arm-bus-volt");
    this.elActCount = document.getElementById("arm-action-count");
    this.elLockedBanner = document.getElementById("arm-locked-banner");
    this.elLockedDetail = document.getElementById("arm-locked-detail");
    this.elJointsList = document.getElementById("arm-joints-list");

    this.elSpeed = document.getElementById("arm-speed-select");
    this.elTorqueLimit = document.getElementById("arm-torque-select");
    this.elBtnUpright = document.getElementById("btn-arm-upright");
    this.elBtnTorqueOn = document.getElementById("btn-arm-torque-on");
    this.elBtnTorqueOff = document.getElementById("btn-arm-torque-off");
    this.elBtnStop = document.getElementById("btn-arm-stop");

    // 10 Hz trailing-edge throttle state for move_arm_ticks
    this.pendingTicks = [null, null, null, null, null, null];
    this.throttleTimer = null;
    this.lastSentAtMs = 0;

    this.rows = [];
    this.buildJointRows();
    this.bindToolbar();
  }

  buildJointRows() {
    this.elJointsList.textContent = "";
    for (let i = 0; i < JOINT_NAMES.length; i += 1) {
      const row = document.createElement("div");
      row.className = "joint-row";

      const top = document.createElement("div");
      top.className = "joint-top";

      const idWrap = document.createElement("div");
      idWrap.className = "joint-id-wrap";

      const dot = document.createElement("span");
      dot.className = "panel-dot dot-neutral";

      const nameEl = document.createElement("span");
      nameEl.className = "joint-name mono";
      nameEl.textContent = JOINT_NAMES[i];

      const idTag = document.createElement("span");
      idTag.className = "joint-id-tag mono";
      idTag.textContent = `ID ${i + 1}`;

      const faultPill = document.createElement("span");
      faultPill.className = "pill pill-danger mono hidden";
      faultPill.textContent = "FAULT";

      idWrap.append(dot, nameEl, idTag, faultPill);

      const stats = document.createElement("div");
      stats.className = "joint-stats mono";

      const statTicks = this.makeStat("TICKS", "2048");
      const statDeg = this.makeStat("DEG", "+0.0°");

      const loadWrap = document.createElement("span");
      loadWrap.className = "joint-load-wrap";
      const loadTrack = document.createElement("span");
      loadTrack.className = "joint-load-track";
      const loadFill = document.createElement("span");
      loadFill.className = "joint-load-fill";
      loadTrack.appendChild(loadFill);
      const loadVal = document.createElement("strong");
      loadVal.textContent = "0%";
      loadWrap.append(loadTrack, loadVal);

      const statCurr = this.makeStat("", "-- mA");
      const statTemp = this.makeStat("", "--°C");
      const statVolt = this.makeStat("", "--.- V");

      stats.append(
        statTicks.wrap,
        statDeg.wrap,
        loadWrap,
        statCurr.wrap,
        statTemp.wrap,
        statVolt.wrap
      );
      top.append(idWrap, stats);

      const ctrls = document.createElement("div");
      ctrls.className = "joint-controls";

      const btnMinus = document.createElement("button");
      btnMinus.type = "button";
      btnMinus.className = "btn btn-ghost btn-xs mono";
      btnMinus.textContent = "-5°";
      btnMinus.dataset.motionCtrl = "true";

      const slider = document.createElement("input");
      slider.type = "range";
      slider.className = "joint-slider";
      slider.min = String(DEFAULT_MIN_TICKS);
      slider.max = String(DEFAULT_MAX_TICKS);
      slider.step = "1";
      slider.value = "2048";
      slider.dataset.motionCtrl = "true";
      slider.setAttribute("aria-label", `${JOINT_NAMES[i]} target ticks`);

      const btnPlus = document.createElement("button");
      btnPlus.type = "button";
      btnPlus.className = "btn btn-ghost btn-xs mono";
      btnPlus.textContent = "+5°";
      btnPlus.dataset.motionCtrl = "true";

      const rowState = {
        index: i,
        row,
        dot,
        idTag,
        faultPill,
        statTicks,
        statDeg,
        loadFill,
        loadVal,
        statCurr,
        statTemp,
        statVolt,
        btnMinus,
        slider,
        btnPlus,
        dragging: false,
        dragUntilMs: 0,
        lastTicks: 2048,
        minTicks: DEFAULT_MIN_TICKS,
        maxTicks: DEFAULT_MAX_TICKS,
      };

      slider.addEventListener("pointerdown", () => {
        rowState.dragging = true;
      });
      const finishDrag = () => {
        if (rowState.dragging) {
          rowState.dragging = false;
          rowState.dragUntilMs = performance.now() + DRAG_SETTLE_MS;
        }
      };
      slider.addEventListener("pointerup", finishDrag);
      slider.addEventListener("pointercancel", finishDrag);
      slider.addEventListener("change", finishDrag);

      slider.addEventListener("input", () => {
        const target = Number.parseInt(slider.value, 10);
        rowState.dragUntilMs = performance.now() + DRAG_SETTLE_MS;
        statTicks.val.textContent = `${target}`;
        statDeg.val.textContent = `${ticksToDeg(target) >= 0 ? "+" : ""}${ticksToDeg(target).toFixed(1)}°`;
        this.queueJointTick(i, target);
      });

      btnMinus.addEventListener("click", () => {
        const base = Number.parseInt(slider.value, 10) || rowState.lastTicks;
        const next = clamp(base - STEP_5_DEG_TICKS, rowState.minTicks, rowState.maxTicks);
        slider.value = String(next);
        rowState.dragUntilMs = performance.now() + DRAG_SETTLE_MS;
        this.queueJointTick(i, next);
      });

      btnPlus.addEventListener("click", () => {
        const base = Number.parseInt(slider.value, 10) || rowState.lastTicks;
        const next = clamp(base + STEP_5_DEG_TICKS, rowState.minTicks, rowState.maxTicks);
        slider.value = String(next);
        rowState.dragUntilMs = performance.now() + DRAG_SETTLE_MS;
        this.queueJointTick(i, next);
      });

      ctrls.append(btnMinus, slider, btnPlus);
      row.append(top, ctrls);
      this.elJointsList.appendChild(row);
      this.rows.push(rowState);
    }
  }

  makeStat(label, initial) {
    const wrap = document.createElement("span");
    wrap.className = "joint-stat";
    if (label) {
      wrap.append(document.createTextNode(`${label} `));
    }
    const val = document.createElement("strong");
    val.textContent = initial;
    wrap.appendChild(val);
    return { wrap, val };
  }

  bindToolbar() {
    this.elBtnUpright.addEventListener("click", () => {
      this.dispatchAction(
        { type: "go_preset", preset: "upright" },
        "Stand Upright preset dispatched"
      );
    });

    this.elBtnTorqueOn.addEventListener("click", () => {
      this.dispatchAction(
        { type: "set_arm_torque", enabled: true },
        "Arm torque enabled"
      );
    });

    this.elBtnTorqueOff.addEventListener("click", () => {
      this.dispatchAction(
        { type: "set_arm_torque", enabled: false },
        "Arm torque relaxed"
      );
    });

    this.elBtnStop.addEventListener("click", () => {
      this.clearPendingThrottle();
      this.dispatchAction({ type: "stop" }, "Controlled stop dispatched");
    });
  }

  queueJointTick(jointIndex, targetTicks) {
    if (this.locked) {
      this.showLockedBanner("423 LOCKED — Clear hardware E-STOP before moving the arm.");
      return;
    }
    this.pendingTicks[jointIndex] = targetTicks;
    const elapsed = performance.now() - this.lastSentAtMs;
    if (elapsed >= THROTTLE_MS && this.throttleTimer === null) {
      this.flushPendingTicks();
      return;
    }
    if (this.throttleTimer === null) {
      const wait = Math.max(10, THROTTLE_MS - elapsed);
      this.throttleTimer = window.setTimeout(() => {
        this.throttleTimer = null;
        this.flushPendingTicks();
      }, wait);
    }
  }

  flushPendingTicks() {
    const hasAny = this.pendingTicks.some((v) => v !== null);
    if (!hasAny || this.locked) return;
    const ticks = this.pendingTicks.slice();
    this.pendingTicks = [null, null, null, null, null, null];
    this.lastSentAtMs = performance.now();

    const speed = Number.parseInt(this.elSpeed.value, 10) || 220;
    const torqueLimit = Number.parseInt(this.elTorqueLimit.value, 10) || 480;

    this.dispatchAction(
      {
        type: "move_arm_ticks",
        ticks,
        speed,
        torque_limit: torqueLimit,
      },
      null
    );
  }

  clearPendingThrottle() {
    this.pendingTicks = [null, null, null, null, null, null];
    if (this.throttleTimer !== null) {
      window.clearTimeout(this.throttleTimer);
      this.throttleTimer = null;
    }
  }

  async dispatchAction(action, successToast) {
    try {
      const res = await apiPostJson("/action", action);
      if (res.ok) {
        if (successToast) showToast(successToast, "ok", 2200);
        return;
      }
      if (res.status === 423) {
        const detail =
          res.data?.detail || "E-STOP active; explicit human /estop/clear required.";
        this.setLocked(true, detail);
        showToast("423 LOCKED: Hardware E-STOP blocked arm command", "danger", 3500);
        if (this.onEstopLocked) this.onEstopLocked(res.data?.crash || null);
        return;
      }
      const errDetail = res.data?.detail || res.data?.error || `HTTP ${res.status}`;
      showToast(`Action rejected: ${errDetail}`, "warn", 3200);
    } catch (err) {
      showToast(`Action network error: ${err.message}`, "danger", 3200);
    }
  }

  showLockedBanner(detail) {
    this.elLockedDetail.textContent = detail;
    this.elLockedBanner.classList.remove("hidden");
  }

  setLocked(isLocked, detail) {
    const wasLocked = this.locked;
    this.locked = Boolean(isLocked);
    if (this.locked) {
      this.clearPendingThrottle();
      this.elPanel.classList.add("is-locked");
      if (detail) {
        this.showLockedBanner(detail);
      } else if (!wasLocked) {
        this.showLockedBanner(
          "Hardware E-STOP active — arm motion controls are locked until human clear."
        );
      }
    } else {
      this.elPanel.classList.remove("is-locked");
      this.elLockedBanner.classList.add("hidden");
    }

    const ctrls = this.elPanel.querySelectorAll("[data-motion-ctrl='true']");
    ctrls.forEach((el) => {
      el.disabled = this.locked;
    });
  }

  update(telemetry) {
    if (telemetry.estop.latched) {
      const reasonStr = formatCrashReason(telemetry.estop.reason);
      const latStr =
        typeof telemetry.estop.latencyUs === "number"
          ? ` (${telemetry.estop.latencyUs} µs)`
          : "";
      this.setLocked(
        true,
        `E-STOP active: ${reasonStr}${latStr} — motion locked until human clear.`
      );
    } else {
      this.setLocked(false);
    }
    this.elActCount.textContent = `ACT ${telemetry.actionCount ?? 0}`;

    const armHand = telemetry.armHand;
    const nowMs = performance.now();
    let onlineCount = 0;
    let torqueAny = false;
    let voltSum = 0;
    let voltN = 0;

    for (let i = 0; i < this.rows.length; i += 1) {
      const j = normalizeJoint(armHand, i);
      const r = this.rows[i];

      if (j.valid) onlineCount += 1;
      if (j.torqueEnabled) torqueAny = true;
      if (j.voltageV !== null && j.voltageV > 0) {
        voltSum += j.voltageV;
        voltN += 1;
      }

      r.idTag.textContent = `ID ${j.id}`;
      r.lastTicks = j.posTicks;
      r.minTicks = j.minTicks;
      r.maxTicks = j.maxTicks;

      const hasFault = j.status !== 0;
      r.row.classList.toggle("joint-fault", hasFault);
      r.dot.className = hasFault
        ? "panel-dot dot-danger"
        : j.valid
          ? "panel-dot dot-ok"
          : "panel-dot dot-neutral";

      if (hasFault) {
        r.faultPill.classList.remove("hidden");
        r.faultPill.textContent = `ERR 0x${j.status.toString(16).toUpperCase()}`;
      } else {
        r.faultPill.classList.add("hidden");
      }

      // Keep slider bounds synced and never fight active user dragging
      if (Number(r.slider.min) !== j.minTicks) r.slider.min = String(j.minTicks);
      if (Number(r.slider.max) !== j.maxTicks) r.slider.max = String(j.maxTicks);
      const userControlling = r.dragging || nowMs < r.dragUntilMs;
      if (!userControlling) {
        const clamped = clamp(j.posTicks, j.minTicks, j.maxTicks);
        r.slider.value = String(clamped);
        r.statTicks.val.textContent = String(j.posTicks);
        r.statDeg.val.textContent = `${j.deg >= 0 ? "+" : ""}${j.deg.toFixed(1)}°`;
      }

      // Signed load bar (-1000..+1000 raw -> -100%..+100%)
      const loadPct = clamp((j.load / 1000) * 100, -100, 100);
      const absLoad = Math.abs(loadPct);
      r.loadVal.textContent = `${loadPct >= 0 ? "+" : ""}${loadPct.toFixed(0)}%`;
      r.loadFill.style.width = `${absLoad / 2}%`;
      r.loadFill.style.left = loadPct >= 0 ? "50%" : `${50 - absLoad / 2}%`;
      r.loadFill.style.background =
        absLoad >= 65 ? "var(--red)" : absLoad >= 45 ? "var(--amber)" : "var(--cyan)";

      // Current (mA)
      if (j.currentMa !== null) {
        r.statCurr.val.textContent = `${Math.round(j.currentMa)} mA`;
        r.statCurr.wrap.className =
          j.currentMa >= 850
            ? "joint-stat danger"
            : j.currentMa >= 600
              ? "joint-stat warn"
              : "joint-stat";
      } else {
        r.statCurr.val.textContent = "-- mA";
        r.statCurr.wrap.className = "joint-stat";
      }

      // Temperature (degC)
      if (j.tempC !== null) {
        r.statTemp.val.textContent = `${j.tempC}°C`;
        r.statTemp.wrap.className =
          j.tempC >= 68
            ? "joint-stat danger"
            : j.tempC >= 55
              ? "joint-stat warn"
              : "joint-stat";
      } else {
        r.statTemp.val.textContent = "--°C";
        r.statTemp.wrap.className = "joint-stat";
      }

      // Voltage (V)
      if (j.voltageV !== null) {
        r.statVolt.val.textContent = `${j.voltageV.toFixed(1)} V`;
        r.statVolt.wrap.className = j.voltageV < 10.5 ? "joint-stat warn" : "joint-stat";
      } else {
        r.statVolt.val.textContent = "--.- V";
        r.statVolt.wrap.className = "joint-stat";
      }
    }

    const connected = Boolean(armHand?.arm_connected ?? onlineCount > 0);
    const torqueEnabled = Boolean(armHand?.arm_torque_enabled ?? torqueAny);

    this.elLed.className = connected ? "panel-dot dot-ok" : "panel-dot dot-neutral";
    this.elConnPill.textContent = connected ? `ONLINE (${onlineCount}/6)` : "OFFLINE";
    this.elConnPill.className = connected ? "pill pill-ok mono" : "pill pill-neutral mono";

    this.elTorquePill.textContent = torqueEnabled ? "TORQUE ON" : "TORQUE OFF";
    this.elTorquePill.className = torqueEnabled ? "pill pill-cyan mono" : "pill pill-neutral mono";

    this.elBusVolt.textContent = voltN > 0 ? `${(voltSum / voltN).toFixed(1)} V` : "--.- V";
  }

  dispose() {
    this.clearPendingThrottle();
  }
}
