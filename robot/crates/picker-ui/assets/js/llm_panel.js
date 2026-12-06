// Unified LLM Harness / agy-openai-proxy Control Panel
// Shares picker-server's exact backend API (POST /agent/config, POST /agent/step)
// with zero duplicate inference code in the browser.

import { apiPostJson, showToast } from "/ui/telemetry_ws.js";

const DEFAULT_ENDPOINT = "http://127.0.0.1:8787/v1";
const DEFAULT_MODEL = "gemini-4-hydrogen-low";

export class LlmPanel {
  constructor() {
    this.running = false;
    this.localStepping = false;
    this.remoteInFlight = false;
    this.estopLatched = false;
    this.lastEstopBlocked = false;
    this.lastServerConfig = { endpoint: null, model: null, loopHz: null };

    this.elLed = document.getElementById("llm-led");
    this.elStatePill = document.getElementById("llm-state-pill");
    this.elTicksPill = document.getElementById("llm-ticks-pill");
    this.elGateBar = document.getElementById("llm-gate-bar");
    this.elGateText = document.getElementById("llm-gate-text");

    this.elForm = document.getElementById("llm-config-form");
    this.elEndpoint = document.getElementById("llm-endpoint");
    this.elModel = document.getElementById("llm-model");
    this.elHz = document.getElementById("llm-hz");

    this.elBtnApply = document.getElementById("btn-llm-apply");
    this.elBtnStep = document.getElementById("btn-llm-step");
    this.elBtnToggle = document.getElementById("btn-llm-toggle");

    this.elStatTicks = document.getElementById("llm-stat-ticks");
    this.elStatLat = document.getElementById("llm-stat-lat");
    this.elStatTotal = document.getElementById("llm-stat-total");
    this.elStatBlocked = document.getElementById("llm-stat-blocked");

    this.elHttpCode = document.getElementById("llm-http-code");
    this.elLastAction = document.getElementById("llm-last-action");
    this.elLastError = document.getElementById("llm-last-error");

    // Set default endpoint placeholder in JS so index.html remains strictly URL-free.
    this.elEndpoint.placeholder = DEFAULT_ENDPOINT;
    if (!this.elEndpoint.value) {
      this.elEndpoint.value = DEFAULT_ENDPOINT;
    }
    if (!this.elModel.value) {
      this.elModel.value = DEFAULT_MODEL;
    }

    this.bindEvents();
  }

  bindEvents() {
    this.elForm.addEventListener("submit", (ev) => {
      ev.preventDefault();
      this.pushConfig(this.running, "LLM config updated");
    });

    this.elBtnStep.addEventListener("click", () => {
      this.stepOnce();
    });

    this.elBtnToggle.addEventListener("click", () => {
      const nextRunning = !this.running;
      this.pushConfig(
        nextRunning,
        nextRunning ? "LLM closed-loop started" : "LLM closed-loop stopped"
      );
    });
  }

  readConfigForm(runningFlag) {
    const endpoint = this.elEndpoint.value.trim() || DEFAULT_ENDPOINT;
    const model = this.elModel.value.trim() || DEFAULT_MODEL;
    const hzRaw = Number.parseFloat(this.elHz.value);
    const loopHz = Number.isFinite(hzRaw) && hzRaw > 0 ? hzRaw : 1.0;
    return {
      endpoint,
      model,
      loop_hz: loopHz,
      running: Boolean(runningFlag),
    };
  }

  async pushConfig(runningFlag, toastMsg) {
    const payload = this.readConfigForm(runningFlag);
    this.elBtnApply.disabled = true;
    this.elBtnToggle.disabled = true;
    try {
      const res = await apiPostJson("/agent/config", payload);
      if (res.ok) {
        this.running = Boolean(res.data?.running ?? res.data?.enabled ?? payload.running);
        this.renderToggleButton();
        this.clearError();
        if (toastMsg) showToast(toastMsg, "ok", 2200);
      } else {
        const detail = res.data?.detail || res.data?.error || `HTTP ${res.status}`;
        this.showError(`Config failed: ${detail}`);
        showToast(`LLM config error: ${detail}`, "warn", 3200);
      }
    } catch (err) {
      this.showError(`Config network error: ${err.message}`);
      showToast(`LLM config network error: ${err.message}`, "danger", 3200);
    } finally {
      this.elBtnApply.disabled = false;
      this.elBtnToggle.disabled = false;
    }
  }

  async stepOnce() {
    if (this.localStepping) return;
    this.localStepping = true;
    this.elBtnStep.disabled = true;
    this.elBtnStep.textContent = "Stepping...";
    this.renderStateBadges();

    try {
      const res = await apiPostJson("/agent/step", {});
      if (res.ok && res.data) {
        const outcome = res.data.outcome || res.data;
        this.clearError();
        this.renderOutcome(outcome);
        if (outcome.estop_blocked || outcome.status_code === 423) {
          showToast("LLM step returned action, BLOCKED by 423 E-STOP gate", "danger", 3500);
        } else {
          const lat =
            typeof outcome.llm_latency_us === "number"
              ? `${(outcome.llm_latency_us / 1000).toFixed(0)} ms`
              : typeof outcome.last_latency_ms === "number"
                ? `${outcome.last_latency_ms.toFixed(0)} ms`
                : "";
          showToast(`LLM tick complete ${lat}`.trim(), "ok", 2400);
        }
      } else {
        const detail = res.data?.detail || res.data?.error || `HTTP ${res.status}`;
        this.showError(`Step failed: ${detail}`);
        showToast(`LLM step error: ${detail}`, "warn", 3200);
      }
    } catch (err) {
      this.showError(`Step network error: ${err.message}`);
      showToast(`LLM step network error: ${err.message}`, "danger", 3200);
    } finally {
      this.localStepping = false;
      this.elBtnStep.disabled = false;
      this.elBtnStep.textContent = "Step Once (1 LLM Tick)";
      this.renderStateBadges();
    }
  }

  renderOutcome(outcome) {
    if (typeof outcome.step === "number") {
      this.elStatTicks.textContent = String(outcome.step);
      this.elTicksPill.textContent = `TICKS ${outcome.step}`;
    }
    if (typeof outcome.llm_latency_us === "number") {
      this.elStatLat.textContent = `${(outcome.llm_latency_us / 1000).toFixed(0)} ms`;
    } else if (typeof outcome.last_latency_ms === "number") {
      this.elStatLat.textContent = `${outcome.last_latency_ms.toFixed(0)} ms`;
    }
    if (typeof outcome.total_latency_us === "number") {
      this.elStatTotal.textContent = `${(outcome.total_latency_us / 1000).toFixed(0)} ms`;
    } else if (typeof outcome.last_total_latency_ms === "number") {
      this.elStatTotal.textContent = `${outcome.last_total_latency_ms.toFixed(0)} ms`;
    }
    if (outcome.action) {
      this.elLastAction.textContent = JSON.stringify(outcome.action, null, 2);
    }
    if (typeof outcome.status_code === "number") {
      this.setHttpBadge(outcome.status_code, Boolean(outcome.estop_blocked));
    }
    this.lastEstopBlocked = Boolean(outcome.estop_blocked || outcome.status_code === 423);
    this.renderGateBanner();
  }

  setHttpBadge(code, blocked) {
    if (code === null || code === undefined) {
      this.elHttpCode.textContent = "--";
      this.elHttpCode.className = "pill pill-neutral mono";
      return;
    }
    if (blocked || code === 423) {
      this.elHttpCode.textContent = "423 BLOCKED";
      this.elHttpCode.className = "pill pill-danger pill-pulse mono";
    } else if (code >= 200 && code < 300) {
      this.elHttpCode.textContent = `HTTP ${code}`;
      this.elHttpCode.className = "pill pill-ok mono";
    } else {
      this.elHttpCode.textContent = `HTTP ${code}`;
      this.elHttpCode.className = "pill pill-warn mono";
    }
  }

  showError(msg) {
    this.elLastError.textContent = msg;
    this.elLastError.classList.remove("hidden");
  }

  clearError() {
    this.elLastError.textContent = "";
    this.elLastError.classList.add("hidden");
  }

  renderToggleButton() {
    if (this.running) {
      this.elBtnToggle.textContent = "Stop Loop";
      this.elBtnToggle.className = "btn btn-danger-soft btn-sm";
    } else {
      this.elBtnToggle.textContent = "Start Loop";
      this.elBtnToggle.className = "btn btn-ok btn-sm";
    }
  }

  renderGateBanner() {
    if (this.estopLatched) {
      this.elGateBar.className = "gate-indicator gate-blocked mono";
      this.elGateText.textContent = "423 E-STOP OVERRIDE ACTIVE — LLM MOTION BLOCKED";
    } else if (this.lastEstopBlocked) {
      this.elGateBar.className = "gate-indicator gate-blocked mono";
      this.elGateText.textContent = "LAST LLM ACTION BLOCKED BY E-STOP SAFETY GATE";
    } else {
      this.elGateBar.className = "gate-indicator gate-pass mono";
      this.elGateText.textContent = "SAFETY GATE: ARMED & PASSING";
    }
  }

  renderStateBadges() {
    const isStepping = this.localStepping || this.remoteInFlight;
    if (this.estopLatched) {
      this.elLed.className = "panel-dot dot-danger";
      this.elStatePill.textContent = this.running ? "RUNNING (GATED)" : "E-STOP GATED";
      this.elStatePill.className = "pill pill-danger mono";
    } else if (isStepping) {
      this.elLed.className = "panel-dot dot-cyan";
      this.elStatePill.textContent = "STEPPING";
      this.elStatePill.className = "pill pill-cyan mono";
    } else if (this.running) {
      this.elLed.className = "panel-dot dot-ok";
      this.elStatePill.textContent = "RUNNING";
      this.elStatePill.className = "pill pill-ok mono";
    } else {
      this.elLed.className = "panel-dot dot-neutral";
      this.elStatePill.textContent = "IDLE";
      this.elStatePill.className = "pill pill-neutral mono";
    }
  }

  setEstopLatched(latched) {
    this.estopLatched = Boolean(latched);
    this.renderGateBanner();
    this.renderStateBadges();
  }

  update(telemetry) {
    this.estopLatched = Boolean(telemetry.estop.latched);
    const agent = telemetry.agent;

    if (agent) {
      // Sync config values from server whenever server config changes, without clobbering focused inputs
      const active = document.activeElement;
      if (
        agent.endpoint &&
        agent.endpoint !== this.lastServerConfig.endpoint &&
        active !== this.elEndpoint
      ) {
        this.elEndpoint.value = agent.endpoint;
        this.lastServerConfig.endpoint = agent.endpoint;
      }
      if (
        agent.model &&
        agent.model !== this.lastServerConfig.model &&
        active !== this.elModel
      ) {
        this.elModel.value = agent.model;
        this.lastServerConfig.model = agent.model;
      }
      if (
        typeof agent.loopHz === "number" &&
        agent.loopHz !== this.lastServerConfig.loopHz &&
        active !== this.elHz
      ) {
        this.elHz.value = String(agent.loopHz);
        this.lastServerConfig.loopHz = agent.loopHz;
      }

      this.running = agent.running;
      this.remoteInFlight = agent.inFlight;
      this.lastEstopBlocked = agent.lastEstopBlocked;

      this.elTicksPill.textContent = `TICKS ${agent.ticks}`;
      this.elStatTicks.textContent = String(agent.ticks);
      this.elStatLat.textContent =
        typeof agent.lastLatencyMs === "number"
          ? `${agent.lastLatencyMs.toFixed(0)} ms`
          : "-- ms";
      this.elStatTotal.textContent =
        typeof agent.lastTotalLatencyMs === "number"
          ? `${agent.lastTotalLatencyMs.toFixed(0)} ms`
          : "-- ms";

      const blocked = Math.max(agent.blockedCount ?? 0, telemetry.estop.blockedLlmActions ?? 0);
      this.elStatBlocked.textContent = String(blocked);
      this.elStatBlocked.className = blocked > 0 ? "kv-v danger" : "kv-v";

      if (agent.lastAction) {
        this.elLastAction.textContent = JSON.stringify(agent.lastAction, null, 2);
      }
      this.setHttpBadge(agent.lastStatusCode, agent.lastEstopBlocked);

      if (agent.lastError) {
        this.showError(agent.lastError);
      } else {
        this.clearError();
      }
    } else {
      const blocked = telemetry.estop.blockedLlmActions ?? 0;
      this.elStatBlocked.textContent = String(blocked);
      this.elStatBlocked.className = blocked > 0 ? "kv-v danger" : "kv-v";
    }

    this.renderToggleButton();
    this.renderGateBanner();
    this.renderStateBadges();
  }

  dispose() {
    // no background timers
  }
}
