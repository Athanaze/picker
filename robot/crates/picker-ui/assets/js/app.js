// Picker Mission Control Main Orchestrator
// Connects /ws/telemetry with rAF coalescing and fans out cleanly to all modular panels.

import { ArmPanel } from "/ui/arm_panel.js";
import { AssemblyGuideView } from "/ui/assembly_guide.js";
import { CamArmPanel } from "/ui/cam_arm_panel.js";
import { CameraGridManager } from "/ui/cam_stream.js";
import { LlmPanel } from "/ui/llm_panel.js";
import { PlotsView } from "/ui/plots_view.js";
import { HeaderRecIndicator } from "/ui/recordings_panel.js";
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
  const plotsView = new PlotsView({ rootEl: document.getElementById("view-plots") });
  const recIndicator = new HeaderRecIndicator({
    el: document.getElementById("hdr-rec-indicator"),
    onOpen: () => {
      window.location.hash = "#plots";
    },
  });
  const assemblyGuide = new AssemblyGuideView({
    liveOpsEl: document.getElementById("view-live-ops"),
    assemblyEl: document.getElementById("view-assembly-guide"),
    tabOpsEl: document.getElementById("tab-view-ops"),
    tabAssemblyEl: document.getElementById("tab-view-assembly"),
    plotsEl: document.getElementById("view-plots"),
    tabPlotsEl: document.getElementById("tab-view-plots"),
    onViewChanged: (view) => plotsView.setVisible(view === "plots"),
  });
  assemblyGuide.init();

  let safetyBar = null;
  let armPanel = null;
  let camArmPanel = null;

  const syncEstopImmediate = (latched, crash) => {
    if (armPanel) armPanel.setLocked(latched);
    if (camArmPanel) camArmPanel.setLocked(latched, crash);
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

  camArmPanel = new CamArmPanel({
    onEstopLocked: (crash) => {
      syncEstopImmediate(true, crash);
      telemetryClient.fetchStateOnce();
    },
    onCommandSynced: () => {
      if (telemetryClient) telemetryClient.fetchStateOnce();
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
      camArmPanel.update(telemetry);
      sensorsPanel.update(telemetry);
      llmPanel.update(telemetry);
      plotsView.updateTelemetry(telemetry);
      recIndicator.update(telemetry);
    },
  });

  telemetryClient.start();

  window.addEventListener("beforeunload", () => {
    telemetryClient.dispose();
    camGrid.dispose();
    armPanel.dispose();
    camArmPanel.dispose();
    sensorsPanel.dispose();
    llmPanel.dispose();
    safetyBar.dispose();
    assemblyGuide.dispose();
    plotsView.dispose();
    recIndicator.dispose();
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", bootMissionControl, { once: true });
} else {
  bootMissionControl();
}
