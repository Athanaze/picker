import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  Box,
  Cloud,
  CloudRain,
  Crosshair,
  Dices,
  Eye,
  Film,
  FlaskConical,
  HelpCircle,
  Lock,
  Moon,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Sparkles,
  Square,
  Sun,
  Sunset,
  Wind,
  X,
} from 'lucide-react';
import {
  FINGER_NAMES,
  type HarnessStatus,
  type HarnessTraceEntry,
  type LLMConfig,
  type PlatformMode,
  type SimController,
  type SimSnapshot,
  type ViewportCameraPreset,
  type WeatherPreset,
} from '../types/sim';
import type { TraceIndexEntry, TraceIndexFile } from '../types/trace';
import { createDefaultLLMConfig, createLLMHarness } from '../harness';
import { CameraDeck } from './CameraDeck';
import { ControlPanel, FocusLabPanel, type StudioTab } from './ControlPanel';
import { TracePlayer } from './TracePlayer';

export interface HUDProps {
  controller: SimController;
  snapshot: SimSnapshot;
}

const WEATHER_PILLS: Array<{
  id: WeatherPreset;
  label: string;
  icon: React.ReactNode;
}> = [
  { id: 'golden_hour', label: 'Golden', icon: <Sunset size={11} /> },
  { id: 'midday_sun', label: 'Midday', icon: <Sun size={11} /> },
  { id: 'overcast', label: 'Overcast', icon: <Cloud size={11} /> },
  { id: 'light_rain', label: 'Rain', icon: <CloudRain size={11} /> },
  { id: 'gusty_wind', label: 'Wind', icon: <Wind size={11} /> },
  { id: 'dusk', label: 'Dusk', icon: <Moon size={11} /> },
];

const VIEW_PRESETS: Array<{ id: ViewportCameraPreset; label: string }> = [
  { id: 'hero', label: 'Hero' },
  { id: 'arm_closeup', label: 'Arm' },
  { id: 'berry_closeup', label: 'Berry' },
  { id: 'bin_view', label: 'Bin' },
];

const FOCUS_VIEW_PRESETS: Array<{ id: ViewportCameraPreset; label: string }> = [
  { id: 'focus_lab', label: 'Lab' },
  { id: 'focus_macro', label: 'Macro' },
  { id: 'arm_closeup', label: 'Arm' },
  { id: 'berry_closeup', label: 'Berry' },
];

export const HUD: React.FC<HUDProps> = ({ controller, snapshot }) => {
  const harness = useMemo(() => createLLMHarness(controller), [controller]);

  const [harnessStatus, setHarnessStatus] = useState<HarnessStatus>(() =>
    harness.getStatus(),
  );
  const [harnessTrace, setHarnessTrace] = useState<HarnessTraceEntry[]>(() =>
    harness.getTrace(),
  );
  const [harnessConfig, setHarnessConfig] = useState<LLMConfig>(() =>
    harness.getConfig() ?? createDefaultLLMConfig(),
  );

  // Start collapsed so >90% of viewport showcases the photorealistic 3D scene;
  // auto-expands to LLM Harness tab when Run Harvest Demo or VLM runs.
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<StudioTab>('harness');
  const [showHelp, setShowHelp] = useState(false);

  // Live Sim vs Read-Only Trace Replay Studio mode
  const [appMode, setAppMode] = useState<'live' | 'replay'>(() =>
    snapshot.replay.active ? 'replay' : 'live',
  );
  const [traces, setTraces] = useState<TraceIndexEntry[]>([]);
  const [loadingIndex, setLoadingIndex] = useState(false);
  const [indexError, setIndexError] = useState<string | null>(null);

  const isReplayMode = appMode === 'replay' || snapshot.replay.active;
  const isFocusMode = !isReplayMode && snapshot.sceneMode === 'focus';

  const refreshTraceIndex = useCallback(async () => {
    setLoadingIndex(true);
    setIndexError(null);
    try {
      const res = await fetch('/traces/index.json', { cache: 'no-store' });
      if (res.status === 404) {
        setTraces([]);
        return;
      }
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} fetching /traces/index.json`);
      }
      const data = (await res.json()) as Partial<TraceIndexFile> | TraceIndexEntry[];
      const list = Array.isArray(data)
        ? data
        : Array.isArray(data?.traces)
          ? data.traces
          : [];
      setTraces(list);
    } catch (err) {
      setIndexError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingIndex(false);
    }
  }, []);

  useEffect(() => {
    void refreshTraceIndex();
  }, [refreshTraceIndex]);

  // Sync UI into Replay Mode whenever a trace is loaded programmatically via window.__SIM__
  useEffect(() => {
    if (snapshot.replay.active) {
      setAppMode('replay');
    }
  }, [snapshot.replay.active]);

  // Auto-collapse heavy orchard studio drawer when switching into Physics Focus Lab
  useEffect(() => {
    if (snapshot.sceneMode === 'focus') {
      setDrawerOpen(false);
    }
  }, [snapshot.sceneMode]);

  const enterReplayStudio = () => {
    harness.stop();
    controller.setSelectedBerryId(null);
    if (snapshot.sceneMode === 'focus') {
      controller.setSceneMode('orchard');
    }
    setAppMode('replay');
    void refreshTraceIndex();
  };

  const enterFocusLab = () => {
    harness.stop();
    controller.setSelectedBerryId(null);
    if (snapshot.replay.active) {
      controller.exitReplayMode();
    }
    setAppMode('live');
    setDrawerOpen(false);
    controller.setSceneMode('focus');
  };

  const exitToLiveSim = () => {
    if (snapshot.replay.active) {
      controller.exitReplayMode();
    }
    if (snapshot.sceneMode !== 'orchard') {
      controller.setSceneMode('orchard');
    }
    setAppMode('live');
  };

  useEffect(() => {
    harness.attachToController();
    const unsub = harness.subscribe(({ status, trace, config }) => {
      setHarnessStatus(status);
      setHarnessTrace(trace);
      setHarnessConfig(config);
      if (status.running) {
        setActiveTab('harness');
        setDrawerOpen(true);
      }
    });
    return () => {
      unsub();
      harness.stop();
    };
  }, [harness]);

  // Keyboard WASD + Q/E mobile base driving when not typing in an input/textarea
  useEffect(() => {
    const pressed = new Set<string>();

    const syncVelocity = () => {
      let vx = 0;
      let vy = 0;
      let yawRate = 0;
      const isQuad = controller.getState().base.mode === 'quadruped';

      if (pressed.has('w')) vx += 0.42;
      if (pressed.has('s')) vx -= 0.42;
      if (pressed.has('a')) {
        if (isQuad) vy -= 0.25;
        else yawRate += 0.7;
      }
      if (pressed.has('d')) {
        if (isQuad) vy += 0.25;
        else yawRate -= 0.7;
      }
      if (pressed.has('q')) yawRate += 0.75;
      if (pressed.has('e')) yawRate -= 0.75;

      controller.setBaseVelocity({ vx, vy, yawRate });
    };

    const isEditable = (el: EventTarget | null) => {
      if (!(el instanceof HTMLElement)) return false;
      const tag = el.tagName;
      return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (isEditable(e.target) || e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === 'escape') {
        controller.setSelectedBerryId(null);
        setShowHelp(false);
        return;
      }
      if (k === '1') {
        controller.setViewportCamera(
          controller.getState().sceneMode === 'focus' ? 'focus_lab' : 'hero',
        );
        return;
      }
      if (k === '2') {
        controller.setViewportCamera(
          controller.getState().sceneMode === 'focus' ? 'focus_macro' : 'arm_closeup',
        );
        return;
      }
      if (k === '3') {
        controller.setViewportCamera('berry_closeup');
        return;
      }
      if (k === '4') {
        controller.setViewportCamera('bin_view');
        return;
      }
      if (k === '?') {
        setShowHelp((v) => !v);
        return;
      }
      // Disable live WASD mobile base driving during Read-Only Replay or stationary Focus Lab mode
      const curState = controller.getState();
      if (curState.replay.active || curState.sceneMode === 'focus' || appMode === 'replay') return;
      if (['w', 'a', 's', 'd', 'q', 'e'].includes(k) && !pressed.has(k)) {
        pressed.add(k);
        syncVelocity();
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if (pressed.has(k)) {
        pressed.delete(k);
        if (!controller.getState().replay.active) {
          syncVelocity();
        }
      }
    };

    const onBlur = () => {
      if (pressed.size > 0) {
        pressed.clear();
        if (!controller.getState().replay.active) {
          controller.setBaseVelocity({ vx: 0, vy: 0, yawRate: 0 }, 0);
        }
      }
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    window.addEventListener('blur', onBlur);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
      window.removeEventListener('blur', onBlur);
    };
  }, [controller, appMode]);

  // Click-on-berry selection in the 3D viewport (Live Sim only; ignores OrbitControls drags >= 6px)
  useEffect(() => {
    if (isReplayMode) return;
    let downX = 0;
    let downY = 0;
    let downCanvas: HTMLCanvasElement | null = null;

    const onPointerDown = (e: PointerEvent) => {
      if (e.button !== 0) return;
      const target = e.target;
      if (
        target instanceof HTMLCanvasElement &&
        target.closest('.sim-viewport') !== null
      ) {
        downX = e.clientX;
        downY = e.clientY;
        downCanvas = target;
      } else {
        downCanvas = null;
      }
    };

    const onPointerUp = (e: PointerEvent) => {
      if (!downCanvas || e.target !== downCanvas) {
        downCanvas = null;
        return;
      }
      const dx = e.clientX - downX;
      const dy = e.clientY - downY;
      const canvas = downCanvas;
      downCanvas = null;

      if (dx * dx + dy * dy > 36) return; // Dragged to orbit

      const rect = canvas.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const ndcX = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      const ndcY = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      controller.selectBerryAtNDC(ndcX, ndcY);
    };

    window.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('pointerup', onPointerUp);
    return () => {
      window.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('pointerup', onPointerUp);
    };
  }, [controller, isReplayMode]);

  const selectedBerry = snapshot.selectedBerryId
    ? snapshot.berries.find((b) => b.id === snapshot.selectedBerryId) ?? null
    : null;
  const selectedScreenPos = selectedBerry
    ? controller.projectWorldToScreen(selectedBerry.worldPos)
    : null;

  const ripeRemaining = Math.max(
    0,
    snapshot.berries.filter((b) => b.state === 'attached' && b.ripeness >= 0.65).length,
  );

  // Live soft-body contact & strain summary for Focus Lab top bar badge
  const focusMetrics = useMemo(() => {
    const fb = snapshot.fingerContactFeedback;
    const fbPads = fb ? fb.forcesN.filter((f) => f > 0.02).length : 0;
    const fbForceSum = fb
      ? fb.forcesN[0] + fb.forcesN[1] + fb.forcesN[2] + fb.forcesN[3]
      : 0;
    const fingersTouching = FINGER_NAMES.filter(
      (f) => snapshot.hand.fingers[f].contactForceN > 0.02,
    ).length;
    let maxBerryPads = 0;
    let peakElastic = 0;
    let peakPlastic = 0;
    let peakBruise = 0;
    let anySquished = Boolean(fb?.anyRuptured);
    for (const b of snapshot.berries) {
      if ((b.contactFingerCount ?? 0) > maxBerryPads) {
        maxBerryPads = b.contactFingerCount ?? 0;
      }
      if ((b.elasticStrain ?? 0) > peakElastic) peakElastic = b.elasticStrain ?? 0;
      if ((b.plasticStrain ?? 0) > peakPlastic) peakPlastic = b.plasticStrain ?? 0;
      if (b.bruiseLevel > peakBruise) peakBruise = b.bruiseLevel;
      if (b.squished) anySquished = true;
    }
    const activePads = Math.max(maxBerryPads, fingersTouching, fbPads);
    const squeezeForceN = Math.max(
      snapshot.hand.gripSqueezeForceN,
      snapshot.hand.totalContactForceN,
      fbForceSum,
    );
    const held = Boolean(snapshot.hand.heldBerryId);
    const stateLabel = anySquished
      ? 'SQUISHED'
      : held
        ? 'HELD'
        : peakBruise > 0.08
          ? 'BRUISED'
          : activePads > 0
            ? 'CONTACT'
            : 'IDLE';
    const stateColor = anySquished
      ? '#fb7185'
      : held
        ? '#34d399'
        : peakBruise > 0.08
          ? '#fbbf24'
          : activePads > 0
            ? '#38bdf8'
            : '#94a3b8';

    return {
      activePads,
      squeezeForceN,
      peakElasticPct: Math.round(peakElastic * 100),
      peakPlasticPct: Math.round(peakPlastic * 100),
      anySquished,
      held,
      stateLabel,
      stateColor,
    };
  }, [snapshot.berries, snapshot.hand, snapshot.fingerContactFeedback]);

  return (
    <div
      style={{
        position: 'absolute',
        inset: 0,
        pointerEvents: 'none',
        zIndex: 10,
      }}
    >
      {/* Top Sleek Glassmorphic Status & Action Bar */}
      <header
        data-testid="top-hud"
        className="glass-panel"
        style={{
          position: 'absolute',
          top: 10,
          left: 10,
          right: 10,
          height: 42,
          padding: '0 8px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
          pointerEvents: 'auto',
          zIndex: 25,
          whiteSpace: 'nowrap',
        }}
      >
        {/* Left: Brand + Mode Switcher + Harvest Telemetry */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0 }}>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: 'radial-gradient(circle at 35% 35%, #fb7185, #be123c)',
                boxShadow: '0 0 8px rgba(244,63,94,0.75)',
              }}
            />
            <span style={{ fontWeight: 800, fontSize: 12, letterSpacing: '0.01em' }}>
              RubusBot
            </span>
          </div>

          {/* Segmented Live | Focus Lab | Replay Mode Switcher */}
          <div
            style={{
              display: 'flex',
              padding: 2,
              borderRadius: 6,
              background: 'rgba(15, 23, 42, 0.85)',
              border: '1px solid var(--border-subtle)',
              flexShrink: 0,
            }}
          >
            <button
              type="button"
              data-testid="mode-live"
              title="Live interactive orchard simulator"
              onClick={exitToLiveSim}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 3,
                padding: '3px 5px',
                borderRadius: 4,
                border: 'none',
                fontSize: 10,
                fontWeight: 700,
                background:
                  !isReplayMode && !isFocusMode ? 'rgba(16, 185, 129, 0.24)' : 'transparent',
                color: !isReplayMode && !isFocusMode ? '#a7f3d0' : 'var(--text-secondary)',
              }}
            >
              <Radio size={10} />
              Live
            </button>
            <button
              type="button"
              data-testid="mode-focus"
              title="Distraction-free single-plant Soft-Body Physics Focus Lab"
              onClick={enterFocusLab}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 3,
                padding: '3px 5px',
                borderRadius: 4,
                border: 'none',
                fontSize: 10,
                fontWeight: 700,
                background: isFocusMode ? 'rgba(34, 211, 238, 0.26)' : 'transparent',
                color: isFocusMode ? '#cffafe' : 'var(--text-secondary)',
              }}
            >
              <FlaskConical size={10} />
              Focus Lab
            </button>
            <button
              type="button"
              data-testid="mode-replay"
              title="Read-only recorded trace replay studio"
              onClick={enterReplayStudio}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 3,
                padding: '3px 5px',
                borderRadius: 4,
                border: 'none',
                fontSize: 10,
                fontWeight: 700,
                background: isReplayMode ? 'rgba(56, 189, 248, 0.28)' : 'transparent',
                color: isReplayMode ? '#e0f2fe' : 'var(--text-secondary)',
              }}
            >
              <Film size={10} />
              Replay
              <span
                className="mono"
                style={{
                  fontSize: 9,
                  padding: '0 4px',
                  borderRadius: 99,
                  background: isReplayMode
                    ? 'rgba(56, 189, 248, 0.35)'
                    : 'rgba(148, 163, 184, 0.2)',
                  color: isReplayMode ? '#f0f9ff' : '#cbd5e1',
                }}
              >
                {traces.length}
              </span>
            </button>
          </div>

          <Divider />

          {isFocusMode ? (
            <div
              data-testid="focus-contact-readout"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 7,
                padding: '3px 9px',
                borderRadius: 99,
                background: focusMetrics.anySquished
                  ? 'rgba(244, 63, 94, 0.16)'
                  : 'rgba(15, 23, 42, 0.78)',
                border: focusMetrics.anySquished
                  ? '1px solid rgba(244, 63, 94, 0.65)'
                  : '1px solid var(--border-subtle)',
                flexShrink: 0,
              }}
            >
              <Activity size={11} color={focusMetrics.stateColor} />
              <span
                className="mono"
                style={{
                  fontSize: 10,
                  fontWeight: 800,
                  color: focusMetrics.stateColor,
                  letterSpacing: '0.03em',
                }}
              >
                {focusMetrics.stateLabel}
              </span>
              <span className="mono" style={{ fontSize: 10.5, color: '#e2e8f0' }}>
                {focusMetrics.activePads} pads
              </span>
              <span className="mono" style={{ fontSize: 10.5, color: '#7dd3fc' }}>
                {focusMetrics.squeezeForceN.toFixed(2)} N
              </span>
              <span className="mono" style={{ fontSize: 10.5, color: '#c4b5fd' }}>
                ε {focusMetrics.peakElasticPct}%
              </span>
              <span
                className="mono"
                style={{
                  fontSize: 10.5,
                  color: focusMetrics.peakPlasticPct > 0 ? '#fbbf24' : '#94a3b8',
                }}
              >
                P {focusMetrics.peakPlasticPct}%
              </span>
              {snapshot.focusScenarioRunning && (
                <span
                  className="mono"
                  style={{
                    fontSize: 9.5,
                    padding: '1px 6px',
                    borderRadius: 99,
                    background: 'rgba(16, 185, 129, 0.22)',
                    border: '1px solid rgba(16, 185, 129, 0.6)',
                    color: '#a7f3d0',
                  }}
                >
                  {snapshot.focusScenarioRunning}
                </span>
              )}
            </div>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexShrink: 0 }}>
              <StatChip
                testId="stat-binned"
                label="Binned"
                value={String(snapshot.harvest.binnedCount)}
                color="#34d399"
              />
              <StatChip
                testId="stat-ripe"
                label="Ripe"
                value={String(ripeRemaining)}
                color="#fb7185"
              />
              <StatChip
                testId="stat-bruised"
                label="Bruised"
                value={String(snapshot.harvest.bruisedCount)}
                color={snapshot.harvest.bruisedCount > 0 ? '#f59e0b' : '#94a3b8'}
              />
              {(snapshot.harvest.squishedCount ?? 0) > 0 && (
                <StatChip
                  testId="stat-squished"
                  label="Squished"
                  value={String(snapshot.harvest.squishedCount ?? 0)}
                  color="#f43f5e"
                />
              )}
              <StatChip
                testId="stat-quality"
                label="Quality"
                value={`${Math.round(snapshot.harvest.averageQuality)}%`}
                color="#38bdf8"
              />
            </div>
          )}
        </div>

        {/* Center: Live Platform/Weather Controls OR Focus Lab Views OR Read-Only Replay Banner */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
          {isReplayMode ? (
            <div
              data-testid="readonly-replay-banner"
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                padding: '3px 10px',
                borderRadius: 99,
                border: '1px solid rgba(245, 158, 11, 0.65)',
                background: 'rgba(245, 158, 11, 0.16)',
                color: '#fde68a',
                fontSize: 10.5,
                fontWeight: 800,
                letterSpacing: '0.04em',
              }}
            >
              <Lock size={11} />
              READ-ONLY REPLAY
              {snapshot.replay.traceTitle && (
                <span
                  style={{
                    fontWeight: 600,
                    color: '#fef3c7',
                    maxWidth: 200,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                    letterSpacing: 'normal',
                  }}
                >
                  · {snapshot.replay.traceTitle}
                </span>
              )}
            </div>
          ) : isFocusMode ? null : (
            <>
              {/* Platform Toggle */}
              <div
                style={{
                  display: 'flex',
                  padding: 2,
                  borderRadius: 6,
                  background: 'rgba(15, 23, 42, 0.8)',
                  border: '1px solid var(--border-subtle)',
                }}
              >
                {(
                  [
                    { id: 'quadruped', label: 'AgriPup', title: 'AgriPup-Q12 Quadruped' },
                    { id: 'rover', label: 'LeRover', title: 'LeRover-4WD Mini' },
                  ] as Array<{ id: PlatformMode; label: string; title: string }>
                ).map((plat) => {
                  const active = snapshot.base.mode === plat.id;
                  return (
                    <button
                      key={plat.id}
                      type="button"
                      data-testid={`platform-${plat.id}`}
                      title={plat.title}
                      onClick={() => controller.setPlatformMode(plat.id)}
                      style={{
                        padding: '3px 5px',
                        borderRadius: 4,
                        border: 'none',
                        fontSize: 10,
                        fontWeight: 600,
                        background: active ? 'rgba(56, 189, 248, 0.24)' : 'transparent',
                        color: active ? '#e0f2fe' : 'var(--text-secondary)',
                      }}
                    >
                      {plat.label}
                    </button>
                  );
                })}
              </div>

              {/* Weather Quick-Pills */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                {WEATHER_PILLS.map((w) => {
                  const active = snapshot.weather.preset === w.id;
                  return (
                    <button
                      key={w.id}
                      type="button"
                      data-testid={`weather-${w.id}`}
                      onClick={() => controller.setWeatherPreset(w.id)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 2,
                        padding: '3px 4px',
                        borderRadius: 5,
                        fontSize: 9.5,
                        fontWeight: 600,
                        border: active
                          ? '1px solid rgba(56, 189, 248, 0.7)'
                          : '1px solid transparent',
                        background: active
                          ? 'rgba(56, 189, 248, 0.2)'
                          : 'rgba(15, 23, 42, 0.55)',
                        color: active ? '#e0f2fe' : 'var(--text-secondary)',
                      }}
                    >
                      {w.icon}
                      <span>{w.label}</span>
                    </button>
                  );
                })}
              </div>
              <Divider />
            </>
          )}

          {isReplayMode && <Divider />}

          {/* Quick Viewport Angles (100% Interactive in Live, Focus Lab & Replay Modes) */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Eye size={11} color="var(--text-muted)" style={{ marginRight: 2 }} />
            {(isFocusMode ? FOCUS_VIEW_PRESETS : VIEW_PRESETS).map((vp) => (
              <button
                key={vp.id}
                type="button"
                data-testid={`view-${vp.id}`}
                onClick={() => controller.setViewportCamera(vp.id)}
                style={{
                  padding: '2px 4px',
                  borderRadius: 4,
                  border: '1px solid transparent',
                  background: 'transparent',
                  color: 'var(--text-secondary)',
                  fontSize: 10,
                }}
              >
                {vp.label}
              </button>
            ))}
          </div>
        </div>

        {/* Right: Recording Badge / Focus Debug / Run Harvest Demo / Replay Post-FX + Help + FPS */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
          {snapshot.recording && !isReplayMode && !isFocusMode && (
            <span
              data-testid="recording-badge"
              className="mono"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
                padding: '3px 7px',
                borderRadius: 99,
                background: 'rgba(244, 63, 94, 0.24)',
                border: '1px solid rgba(244, 63, 94, 0.8)',
                color: '#fecdd3',
                fontSize: 10,
                fontWeight: 800,
              }}
            >
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  background: '#fb7185',
                }}
              />
              REC
            </span>
          )}

          {isReplayMode ? (
            <button
              type="button"
              onClick={() =>
                controller.setPostFX({ enabled: !snapshot.postFx.enabled })
              }
              title="Toggle GPU Post-FX (AgX / GTAO / Bokeh)"
              style={{
                padding: '4px 8px',
                borderRadius: 6,
                fontSize: 10.5,
                fontWeight: 700,
                border: snapshot.postFx.enabled
                  ? '1px solid rgba(167, 139, 250, 0.7)'
                  : '1px solid var(--border-subtle)',
                background: snapshot.postFx.enabled
                  ? 'rgba(167, 139, 250, 0.2)'
                  : 'rgba(15, 23, 42, 0.72)',
                color: snapshot.postFx.enabled ? '#ede9fe' : 'var(--text-muted)',
              }}
            >
              Post-FX {snapshot.postFx.enabled ? 'ON' : 'OFF'}
            </button>
          ) : isFocusMode ? (
            <>
              <button
                type="button"
                data-testid="btn-physics-debug-top"
                title="Toggle live wireframe colliders & soft-body contact force vectors"
                onClick={() => controller.setPhysicsDebug(!snapshot.physicsDebug)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '4px 9px',
                  borderRadius: 6,
                  fontSize: 10.5,
                  fontWeight: 700,
                  border: snapshot.physicsDebug
                    ? '1px solid rgba(34, 211, 238, 0.85)'
                    : '1px solid var(--border-subtle)',
                  background: snapshot.physicsDebug
                    ? 'rgba(34, 211, 238, 0.22)'
                    : 'rgba(15, 23, 42, 0.72)',
                  color: snapshot.physicsDebug ? '#cffafe' : '#cbd5e1',
                }}
              >
                <Box size={11} />
                Physics Debug {snapshot.physicsDebug ? 'ON' : 'OFF'}
              </button>

              <button
                type="button"
                title={snapshot.paused ? 'Resume physics' : 'Pause physics'}
                onClick={() => controller.setPaused(!snapshot.paused)}
                style={iconTopBtnStyle}
              >
                {snapshot.paused ? <Play size={12} /> : <Pause size={12} />}
              </button>

              <button
                type="button"
                title="Reset Focus Lab plant & arm"
                onClick={() => {
                  controller.stopFocusScenario?.();
                  controller.resetSim();
                }}
                style={iconTopBtnStyle}
              >
                <RotateCcw size={12} />
              </button>
            </>
          ) : (
            <>
              {!harnessStatus.running ? (
                <button
                  type="button"
                  data-testid="btn-run-demo"
                  onClick={() => {
                    setActiveTab('harness');
                    setDrawerOpen(true);
                    void harness.runAutonomousDemo(2);
                  }}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '4px 8px',
                    borderRadius: 6,
                    border: '1px solid rgba(16, 185, 129, 0.8)',
                    background:
                      'linear-gradient(135deg, rgba(16,185,129,0.34), rgba(5,150,105,0.28))',
                    color: '#d1fae5',
                    fontWeight: 700,
                    fontSize: 10.5,
                    boxShadow: '0 0 14px rgba(16, 185, 129, 0.25)',
                  }}
                >
                  <Sparkles size={11} />
                  Run Harvest Demo
                </button>
              ) : (
                <button
                  type="button"
                  data-testid="btn-stop-demo"
                  onClick={() => harness.stop()}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 4,
                    padding: '4px 8px',
                    borderRadius: 6,
                    border: '1px solid rgba(244, 63, 94, 0.85)',
                    background: 'rgba(244, 63, 94, 0.28)',
                    color: '#ffe4e6',
                    fontWeight: 700,
                    fontSize: 10.5,
                  }}
                >
                  <Square size={10} fill="currentColor" />
                  Stop Demo
                </button>
              )}

              <button
                type="button"
                title="New procedural raspberry bush seed"
                onClick={() => controller.regeneratePlants()}
                style={iconTopBtnStyle}
              >
                <Dices size={13} />
              </button>

              <button
                type="button"
                title={snapshot.paused ? 'Resume physics' : 'Pause physics'}
                onClick={() => controller.setPaused(!snapshot.paused)}
                style={iconTopBtnStyle}
              >
                {snapshot.paused ? <Play size={12} /> : <Pause size={12} />}
              </button>

              <button
                type="button"
                title="Reset simulator"
                onClick={() => controller.resetSim()}
                style={iconTopBtnStyle}
              >
                <RotateCcw size={12} />
              </button>
            </>
          )}

          <button
            type="button"
            data-testid="btn-help-cheatsheet"
            title="Keyboard shortcuts & interaction guide (?)"
            onClick={() => setShowHelp((v) => !v)}
            style={{
              ...iconTopBtnStyle,
              borderColor: showHelp ? 'rgba(56,189,248,0.8)' : 'var(--border-subtle)',
              color: showHelp ? '#7dd3fc' : '#cbd5e1',
            }}
          >
            <HelpCircle size={13} />
          </button>

          <span
            className="mono"
            style={{ fontSize: 10.5, color: 'var(--text-muted)', minWidth: 38, textAlign: 'right' }}
          >
            {snapshot.fps} fps
          </span>
        </div>
      </header>

      {/* Compact Keyboard & Interaction Cheat-Sheet Popover */}
      {showHelp && (
        <div
          data-testid="help-cheatsheet-popover"
          className="glass-panel-strong"
          style={{
            position: 'absolute',
            top: 60,
            right: drawerOpen ? 336 : 68,
            width: 268,
            padding: 11,
            zIndex: 30,
            pointerEvents: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: 7,
            borderColor: 'rgba(56, 189, 248, 0.35)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span style={{ fontWeight: 700, fontSize: 11.5, color: '#e0f2fe' }}>
              Controls &amp; Shortcuts
            </span>
            <button
              type="button"
              onClick={() => setShowHelp(false)}
              style={{
                background: 'transparent',
                border: 'none',
                color: 'var(--text-secondary)',
                padding: 0,
                display: 'flex',
              }}
            >
              <X size={13} />
            </button>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 11 }}>
            <ShortcutRow keys="W A S D" desc="Trot / drive mobile base" />
            <ShortcutRow keys="Q / E" desc="Yaw turn robot left / right" />
            <ShortcutRow keys="1 2 3 4" desc="Hero / Arm / Berry / Bin views" />
            <ShortcutRow keys="Click Berry" desc="Inspect ripeness & Pick berry" />
            <ShortcutRow keys="Drag / Scroll" desc="Orbit, zoom & right-drag pan" />
            <ShortcutRow keys="Esc" desc="Clear selection / close help" />
          </div>
        </div>
      )}

      {/* Floating Click-to-Pick Selected Berry Callout Badge (Live Sim only) */}
      {!isReplayMode && selectedBerry && selectedScreenPos && selectedScreenPos.visible && (
        <div
          data-testid="selected-berry-badge"
          className="glass-panel-strong"
          style={{
            position: 'absolute',
            left: Math.max(
              14,
              Math.min(
                (typeof window !== 'undefined' ? window.innerWidth : 1280) - 270,
                selectedScreenPos.x + 14,
              ),
            ),
            top: Math.max(
              62,
              Math.min(
                (typeof window !== 'undefined' ? window.innerHeight : 720) - 96,
                selectedScreenPos.y - 26,
              ),
            ),
            zIndex: 22,
            pointerEvents: 'auto',
            padding: '7px 9px',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            borderColor:
              selectedBerry.ripeness >= 0.65
                ? 'rgba(244, 63, 94, 0.7)'
                : 'rgba(245, 158, 11, 0.65)',
          }}
        >
          <Crosshair
            size={13}
            color={selectedBerry.ripeness >= 0.65 ? '#fb7185' : '#fbbf24'}
          />
          <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 700 }}>
              <span>Selected Berry</span>
              <span
                className="mono"
                style={{
                  fontSize: 10,
                  padding: '0 4px',
                  borderRadius: 4,
                  background:
                    selectedBerry.ripeness >= 0.65
                      ? 'rgba(244, 63, 94, 0.25)'
                      : selectedBerry.ripeness >= 0.42
                        ? 'rgba(251, 146, 60, 0.24)'
                        : 'rgba(132, 204, 22, 0.22)',
                  color:
                    selectedBerry.ripeness >= 0.65
                      ? '#fda4af'
                      : selectedBerry.ripeness >= 0.42
                        ? '#fed7aa'
                        : '#bef264',
                }}
              >
                {selectedBerry.ripeness >= 0.65
                  ? 'Ripe'
                  : selectedBerry.ripeness >= 0.42
                    ? 'Turning'
                    : 'Unripe'}{' '}
                {Math.round(selectedBerry.ripeness * 100)}%
              </span>
            </div>
            <div className="mono" style={{ fontSize: 9.5, color: 'var(--text-secondary)' }}>
              {selectedBerry.id} • {selectedBerry.squished ? 'SQUISHED' : selectedBerry.state} • Q
              {Math.round(selectedBerry.qualityScore)}%
              {(selectedBerry.elasticStrain ?? 0) > 0.02
                ? ` • ε${Math.round((selectedBerry.elasticStrain ?? 0) * 100)}%`
                : ''}
            </div>
          </div>

          {selectedBerry.state === 'attached' && !harnessStatus.running && (
            <button
              type="button"
              data-testid="btn-pick-selected-berry"
              onClick={() => {
                setActiveTab('harness');
                setDrawerOpen(true);
                void controller.pickBerryById(selectedBerry.id);
              }}
              style={{
                padding: '4px 8px',
                borderRadius: 5,
                border: '1px solid rgba(16, 185, 129, 0.78)',
                background: 'rgba(16, 185, 129, 0.28)',
                color: '#d1fae5',
                fontWeight: 700,
                fontSize: 10.5,
                whiteSpace: 'nowrap',
              }}
            >
              Pick This Berry
            </button>
          )}

          <button
            type="button"
            title="Clear selection"
            onClick={() => controller.setSelectedBerryId(null)}
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--text-muted)',
              padding: 0,
              display: 'flex',
            }}
          >
            <X size={12} />
          </button>
        </div>
      )}

      {isReplayMode ? (
        <TracePlayer
          controller={controller}
          snapshot={snapshot}
          traces={traces}
          loadingIndex={loadingIndex}
          indexError={indexError}
          onRefreshIndex={refreshTraceIndex}
        />
      ) : isFocusMode ? (
        <>
          {/* Compact Floating Physics Focus Lab Panel (90%+ viewport open for single plant + arm + hand) */}
          <FocusLabPanel
            controller={controller}
            snapshot={snapshot}
            armDrawerOpen={drawerOpen}
            onToggleArmDrawer={() => {
              setActiveTab('robot');
              setDrawerOpen((v) => !v);
            }}
          />

          {/* Only mount manual Robot IK drawer if user explicitly toggles "Arm IK" inside Focus Lab */}
          {drawerOpen && (
            <ControlPanel
              controller={controller}
              snapshot={snapshot}
              harness={harness}
              harnessStatus={harnessStatus}
              harnessTrace={harnessTrace}
              harnessConfig={harnessConfig}
              open={drawerOpen}
              activeTab={activeTab}
              onSelectTab={setActiveTab}
              onToggleOpen={setDrawerOpen}
            />
          )}
        </>
      ) : (
        <>
          {/* Bottom-Left Live 3-Camera Optical Deck & Optics Inspector */}
          <CameraDeck controller={controller} snapshot={snapshot} />

          {/* Right Collapsible Robotics Studio Drawer (LLM Harness / Robot / Env) */}
          <ControlPanel
            controller={controller}
            snapshot={snapshot}
            harness={harness}
            harnessStatus={harnessStatus}
            harnessTrace={harnessTrace}
            harnessConfig={harnessConfig}
            open={drawerOpen}
            activeTab={activeTab}
            onSelectTab={setActiveTab}
            onToggleOpen={setDrawerOpen}
          />
        </>
      )}
    </div>
  );
};

export const StudioHUD = HUD;

const StatChip: React.FC<{
  testId: string;
  label: string;
  value: string;
  color: string;
}> = ({ testId, label, value, color }) => (
  <div
    data-testid={testId}
    style={{ display: 'flex', alignItems: 'baseline', gap: 3, flexShrink: 0 }}
  >
    <span style={{ fontSize: 9.5, color: 'var(--text-muted)' }}>{label}</span>
    <span className="mono" style={{ fontSize: 11.5, fontWeight: 700, color }}>
      {value}
    </span>
  </div>
);

const Divider: React.FC = () => (
  <div
    style={{
      width: 1,
      height: 18,
      background: 'var(--border-subtle)',
      flexShrink: 0,
    }}
  />
);

const ShortcutRow: React.FC<{ keys: string; desc: string }> = ({ keys, desc }) => (
  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
    <span
      className="mono"
      style={{
        padding: '1px 5px',
        borderRadius: 4,
        background: 'rgba(30, 41, 59, 0.9)',
        border: '1px solid var(--border-subtle)',
        fontSize: 10,
        color: '#bae6fd',
        whiteSpace: 'nowrap',
      }}
    >
      {keys}
    </span>
    <span style={{ color: 'var(--text-secondary)', textAlign: 'right', fontSize: 10.5 }}>
      {desc}
    </span>
  </div>
);

const iconTopBtnStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  width: 26,
  height: 26,
  borderRadius: 6,
  border: '1px solid var(--border-subtle)',
  background: 'rgba(15, 23, 42, 0.72)',
  color: '#cbd5e1',
};
