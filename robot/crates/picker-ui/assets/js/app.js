// Picker Mission Control Main Orchestrator
// Connects /ws/telemetry with rAF coalescing and fans out cleanly to all modular panels.

import { ArmPanel } from "/ui/arm_panel.js";
import { CameraGridManager } from "/ui/cam_stream.js";
import { LlmPanel } from "/ui/llm_panel.js";
import { SafetyBar } from "/ui/safety_bar.js";
import { SensorsPanel } from "/ui/sensors_panel.js";
import { TelemetryClient } from "/ui/telemetry_ws.js";

function bootMissionControl() {
  let telemetryClient = null;
  const camGrid = new CameraGridManager({
    onControlSynced: () => {
      if (telemetryClient) telemetryClient.fetchStateOnce();
    },
  });
  const llmPanel = new LlmPanel();

  let safetyBar = null;
  let armPanel = null;

  const syncEstopImmediate = (latched, crash) => {
    if (armPanel) armPanel.setLocked(latched);
    llmPanel.setEstopLatched(latched);
    if (safetyBar && latched && crash) {
      safetyBar.applyEstopView({
        latched: true,
        reason: crash.reason,
        latencyUs: crash.latency_us,
        crashCount: (safetyBar.lastSafety?.crashCount ?? 0) + 1,
        blockedLlmActions: safetyBar.lastSafety?.blockedLlmActions ?? 0,
      });
    }
  };

  safetyBar = new SafetyBar({
    onEstopChanged: (latched, crash) => {
      syncEstopImmediate(latched, crash);
      telemetryClient.fetchStateOnce();
    },
  });

  armPanel = new ArmPanel({
    onEstopLocked: (crash) => {
      syncEstopImmediate(true, crash);
      telemetryClient.fetchStateOnce();
    },
  });

  const sensorsPanel = new SensorsPanel({
    onCrashSimulated: (crash) => {
      if (crash) {
        syncEstopImmediate(true, crash);
      }
      telemetryClient.fetchStateOnce();
    },
  });

  telemetryClient = new TelemetryClient({
    onStatus: (status) => {
      safetyBar.updateWsStatus(status);
    },
    onTelemetry: (telemetry) => {
      safetyBar.update(telemetry);
      camGrid.update(telemetry.cameras);
      armPanel.update(telemetry);
      sensorsPanel.update(telemetry);
      llmPanel.update(telemetry);
    },
  });

  telemetryClient.start();

  window.addEventListener("beforeunload", () => {
    telemetryClient.dispose();
    camGrid.dispose();
    armPanel.dispose();
    sensorsPanel.dispose();
    llmPanel.dispose();
    safetyBar.dispose();
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bootMissionControl, { once: true });
} else {
  bootMissionControl();
}
