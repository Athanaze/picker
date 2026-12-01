import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Aperture,
  Camera,
  ChevronDown,
  ChevronUp,
  Download,
  Flashlight,
  Layers,
  Lock,
  Maximize2,
  RefreshCw,
  RotateCcw,
  Sliders,
  Sparkles,
  Unlock,
  X,
} from 'lucide-react';
import {
  DEFAULT_OPTICAL_PARAMS,
  OPTICAL_CAMERA_IDS,
  type OpticalCameraId,
  type OpticalParams,
  type SimController,
  type SimSnapshot,
} from '../types/sim';
import {
  getSharedNeuralFilter,
  type NeuralFilterState,
} from '../cameras/NeuralFilter';

export interface CameraDeckProps {
  controller: SimController;
  snapshot: SimSnapshot;
}

const SHORT_LABELS: Record<OpticalCameraId, string> = {
  wrist: 'WRIST',
  mast: 'MAST',
  front: 'FRONT',
};

const FSTOP_QUICK_VALUES = [1.4, 2.0, 2.8, 5.6, 16];

export const CameraDeck: React.FC<CameraDeckProps> = ({ controller, snapshot }) => {
  const [collapsed, setCollapsed] = useState(false);
  const [inspectedCam, setInspectedCam] = useState<OpticalCameraId | null>(null);
  const [showReticle, setShowReticle] = useState(true);
  const [inspectorView, setInspectorView] = useState<'rgb' | 'depth' | 'neural'>('rgb');
  const [depthPreviewUrl, setDepthPreviewUrl] = useState<string | null>(null);
  const [splitPct, setSplitPct] = useState(48);
  const [neuralState, setNeuralState] = useState<NeuralFilterState>(() =>
    getSharedNeuralFilter().getState(),
  );

  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const draggingSplitRef = useRef(false);

  useEffect(() => {
    return getSharedNeuralFilter().subscribe((s) => setNeuralState(s));
  }, []);

  // Probe live RTX 3070 / neural server health whenever inspector opens or Neural tab selected
  useEffect(() => {
    if (!inspectedCam) return;
    if (inspectorView === 'neural' || !neuralState.health.checked) {
      void getSharedNeuralFilter().checkHealth();
    }
  }, [inspectedCam, inspectorView, neuralState.health.checked]);

  // Refresh live linearized depth map preview when Depth view is active
  useEffect(() => {
    if (!inspectedCam || inspectorView !== 'depth') return;
    const captureDepth = () => {
      const res = controller.captureCameraDepth?.(inspectedCam);
      if (res?.depthDataUrl) {
        setDepthPreviewUrl(res.depthDataUrl);
      }
    };
    captureDepth();
    const timer = window.setInterval(captureDepth, 320);
    return () => window.clearInterval(timer);
  }, [controller, inspectedCam, inspectorView]);

  const runNeuralPreview = useCallback(
    async (camId: OpticalCameraId) => {
      const filter = getSharedNeuralFilter();
      const shot = controller.captureCamera(camId, 'image/jpeg', filter.getConfig().sendDepth);
      await filter.enhanceFrame(camId, shot.dataUrl, shot.depthDataUrl);
    },
    [controller],
  );

  // Optional auto-refresh loop when Neural AI tab is open and Auto-Refresh is enabled
  useEffect(() => {
    if (
      !inspectedCam ||
      inspectorView !== 'neural' ||
      !neuralState.config.autoRefresh ||
      !neuralState.health.online
    ) {
      return;
    }
    let cancelled = false;
    const timer = window.setInterval(() => {
      if (cancelled || getSharedNeuralFilter().getState().busy) return;
      void runNeuralPreview(inspectedCam);
    }, 1150);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [
    inspectedCam,
    inspectorView,
    neuralState.config.autoRefresh,
    neuralState.health.online,
    runNeuralPreview,
  ]);

  const updateSplitFromClientX = (clientX: number) => {
    const el = splitContainerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0) return;
    const pct = Math.max(2, Math.min(98, ((clientX - rect.left) / rect.width) * 100));
    setSplitPct(pct);
  };

  const tileCanvasRefs = useRef<Record<OpticalCameraId, HTMLCanvasElement | null>>({
    wrist: null,
    mast: null,
    front: null,
  });
  const inspectorCanvasRef = useRef<HTMLCanvasElement | null>(null);

  // Smoothly blit live optically-processed camera frames into visible UI canvases
  useEffect(() => {
    let rafId = 0;
    let lastBlitMs = 0;

    const loop = (nowMs: number) => {
      rafId = requestAnimationFrame(loop);
      if (nowMs - lastBlitMs < 45) return; // ~22 Hz smooth preview blit
      lastBlitMs = nowMs;

      if (!collapsed) {
        for (const id of OPTICAL_CAMERA_IDS) {
          const canvas = tileCanvasRefs.current[id];
          if (canvas) {
            controller.blitCameraToCanvas(id, canvas);
          }
        }
      }

      if (inspectedCam && inspectorCanvasRef.current) {
        controller.blitCameraToCanvas(inspectedCam, inspectorCanvasRef.current);
      }
    };

    rafId = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(rafId);
  }, [controller, collapsed, inspectedCam]);

  const activeParams: OpticalParams | null = inspectedCam
    ? snapshot.cameras[inspectedCam]
    : null;

  const updateParam = (id: OpticalCameraId, patch: Partial<OpticalParams>) => {
    controller.setCameraParams(id, patch);
  };

  const resetCamera = (id: OpticalCameraId) => {
    controller.setCameraParams(id, { ...DEFAULT_OPTICAL_PARAMS[id] });
  };

  const downloadSnapshot = (id: OpticalCameraId) => {
    const shot = controller.captureCamera(id, 'image/png');
    const a = document.createElement('a');
    a.href = shot.dataUrl;
    a.download = `rubusbot_${id}_f${snapshot.cameras[id].fStop.toFixed(1)}.png`;
    a.click();
  };

  return (
    <div
      style={{
        position: 'absolute',
        left: 10,
        bottom: 10,
        zIndex: 18,
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
        pointerEvents: 'none',
      }}
    >
      {/* Enlarged Optical Camera Inspector Modal */}
      {inspectedCam && activeParams && (
        <div
          id="optical-inspector-modal"
          data-testid="optical-inspector-modal"
          role="dialog"
          aria-label="Optical Camera Inspector"
          className="glass-panel-strong"
          style={{
            pointerEvents: 'auto',
            width: 576,
            maxWidth: 'calc(100vw - 360px)',
            padding: 12,
            display: 'grid',
            gridTemplateColumns: '304px 1fr',
            gap: 12,
            borderColor: 'rgba(56, 189, 248, 0.38)',
          }}
        >
          {/* Left: Enlarged Live Optical Preview + RGB/Depth/Neural Tabs + Aperture Compare */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 6,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <Aperture size={14} color="#38bdf8" />
                <span style={{ fontWeight: 600, fontSize: 12 }}>
                  {activeParams.label}
                </span>
              </div>
              <div style={{ display: 'flex', gap: 4 }}>
                {OPTICAL_CAMERA_IDS.map((cid) => (
                  <button
                    key={cid}
                    type="button"
                    data-testid={`inspector-cam-${cid}`}
                    onClick={() => setInspectedCam(cid)}
                    style={{
                      padding: '2px 6px',
                      fontSize: 10,
                      fontWeight: 600,
                      borderRadius: 4,
                      border:
                        cid === inspectedCam
                          ? '1px solid rgba(56,189,248,0.75)'
                          : '1px solid var(--border-subtle)',
                      background:
                        cid === inspectedCam
                          ? 'rgba(56,189,248,0.2)'
                          : 'rgba(15,23,42,0.7)',
                      color: cid === inspectedCam ? '#e0f2fe' : 'var(--text-secondary)',
                    }}
                  >
                    {SHORT_LABELS[cid]}
                  </button>
                ))}
              </div>
            </div>

            {/* Prominent RGB | Depth | Neural Mode Switcher */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: '1fr 1fr 1fr',
                gap: 4,
                padding: 2,
                borderRadius: 6,
                background: 'rgba(15, 23, 42, 0.8)',
                border: '1px solid var(--border-subtle)',
              }}
            >
              {(
                [
                  { id: 'rgb', label: 'RGB Optics' },
                  { id: 'depth', label: 'Depth Map' },
                  { id: 'neural', label: 'Neural AI' },
                ] as const
              ).map((tab) => {
                const active = inspectorView === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    data-testid={`inspector-tab-${tab.id}`}
                    onClick={() => setInspectorView(tab.id)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 4,
                      padding: '3px 6px',
                      borderRadius: 4,
                      border: 'none',
                      fontSize: 10,
                      fontWeight: 700,
                      background: active ? 'rgba(56,189,248,0.25)' : 'transparent',
                      color: active ? '#e0f2fe' : 'var(--text-secondary)',
                    }}
                  >
                    {tab.id === 'depth' && <Layers size={10} />}
                    {tab.id === 'neural' && <Sparkles size={10} />}
                    {tab.label}
                  </button>
                );
              })}
            </div>

            <div
              style={{
                position: 'relative',
                width: 300,
                height: 225,
                borderRadius: 8,
                overflow: 'hidden',
                border: '1px solid rgba(148, 163, 184, 0.25)',
                background: '#06090f',
              }}
            >
              <canvas
                ref={inspectorCanvasRef}
                width={300}
                height={225}
                style={{
                  width: '100%',
                  height: '100%',
                  display: inspectorView === 'rgb' ? 'block' : 'none',
                }}
              />
              {inspectorView === 'depth' && (
                depthPreviewUrl ? (
                  <img
                    src={depthPreviewUrl}
                    alt={`${inspectedCam} linearized depth`}
                    style={{ width: '100%', height: '100%', objectFit: 'cover', display: 'block' }}
                  />
                ) : (
                  <div
                    style={{
                      width: '100%',
                      height: '100%',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      fontSize: 11,
                      color: 'var(--text-muted)',
                    }}
                  >
                    Capturing depth buffer…
                  </div>
                )
              )}
              {inspectorView === 'neural' && (
                <div
                  style={{
                    width: '100%',
                    height: '100%',
                    display: 'flex',
                    flexDirection: 'column',
                    background: '#070b13',
                    position: 'relative',
                  }}
                >
                  {neuralState.lastResult?.enhancedDataUrl ? (
                    <div
                      ref={splitContainerRef}
                      data-testid="neural-split-compare"
                      onPointerDown={(e) => {
                        draggingSplitRef.current = true;
                        (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
                        updateSplitFromClientX(e.clientX);
                      }}
                      onPointerMove={(e) => {
                        if (draggingSplitRef.current) {
                          updateSplitFromClientX(e.clientX);
                        }
                      }}
                      onPointerUp={(e) => {
                        draggingSplitRef.current = false;
                        if ((e.currentTarget as HTMLDivElement).hasPointerCapture(e.pointerId)) {
                          (e.currentTarget as HTMLDivElement).releasePointerCapture(e.pointerId);
                        }
                      }}
                      style={{
                        position: 'relative',
                        width: '100%',
                        height: '100%',
                        cursor: 'ew-resize',
                        overflow: 'hidden',
                        userSelect: 'none',
                      }}
                    >
                      {/* Base Layer: RTX 3070 AI Photorealism Enhanced */}
                      <img
                        src={neuralState.lastResult.enhancedDataUrl}
                        alt="AI Photorealism Enhanced"
                        draggable={false}
                        style={{
                          position: 'absolute',
                          inset: 0,
                          width: '100%',
                          height: '100%',
                          objectFit: 'cover',
                          display: 'block',
                        }}
                      />
                      {/* Top Clipped Layer: Raw WebGL Optical Feed */}
                      <img
                        src={neuralState.lastResult.rawDataUrl}
                        alt="Raw WebGL Optical"
                        draggable={false}
                        style={{
                          position: 'absolute',
                          inset: 0,
                          width: '100%',
                          height: '100%',
                          objectFit: 'cover',
                          display: 'block',
                          clipPath: `inset(0 ${100 - splitPct}% 0 0)`,
                        }}
                      />
                      {/* Draggable Split Divider */}
                      <div
                        style={{
                          position: 'absolute',
                          top: 0,
                          bottom: 0,
                          left: `${splitPct}%`,
                          width: 2,
                          transform: 'translateX(-50%)',
                          background: '#f8fafc',
                          boxShadow: '0 0 8px rgba(0,0,0,0.85)',
                          pointerEvents: 'none',
                        }}
                      >
                        <div
                          style={{
                            position: 'absolute',
                            top: '50%',
                            left: '50%',
                            transform: 'translate(-50%, -50%)',
                            width: 22,
                            height: 22,
                            borderRadius: '50%',
                            background: 'rgba(15, 23, 42, 0.92)',
                            border: '1.5px solid #38bdf8',
                            color: '#e0f2fe',
                            fontSize: 10,
                            fontWeight: 800,
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            boxShadow: '0 2px 8px rgba(0,0,0,0.65)',
                          }}
                        >
                          ↔
                        </div>
                      </div>
                      <span style={splitTagStyle}>RAW WEBGL</span>
                      <span
                        style={{
                          ...splitTagStyle,
                          left: 'auto',
                          right: 4,
                          color: '#a7f3d0',
                          border: '1px solid rgba(16,185,129,0.5)',
                        }}
                      >
                        AI{' '}
                        {neuralState.lastResult.serverLatencyMs ??
                          neuralState.lastResult.latencyMs}
                        ms
                        {neuralState.lastResult.steps
                          ? ` · ${neuralState.lastResult.steps}st`
                          : ''}
                      </span>
                    </div>
                  ) : (
                    <div
                      style={{
                        flex: 1,
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center',
                        justifyContent: 'center',
                        padding: 12,
                        gap: 7,
                        textAlign: 'center',
                      }}
                    >
                      <Sparkles size={18} color="#38bdf8" />
                      <div
                        data-testid="neural-health-badge"
                        className="mono"
                        style={{
                          padding: '2px 7px',
                          borderRadius: 99,
                          fontSize: 9.5,
                          fontWeight: 700,
                          border: neuralState.health.online
                            ? '1px solid rgba(16,185,129,0.75)'
                            : '1px solid rgba(245,158,11,0.5)',
                          background: neuralState.health.online
                            ? 'rgba(16,185,129,0.18)'
                            : 'rgba(245,158,11,0.14)',
                          color: neuralState.health.online ? '#a7f3d0' : '#fde68a',
                        }}
                      >
                        {neuralState.health.online
                          ? `${neuralState.health.gpu ?? 'GPU'} · ONLINE`
                          : 'Offline — run ./neural-server/run.sh'}
                      </div>
                      <div style={{ fontSize: 10.5, color: '#cbd5e1', lineHeight: 1.35 }}>
                        Depth-ControlNet + LCM-LoRA AI Photorealism (Raw ↔ AI Split)
                      </div>
                      {neuralState.lastError && (
                        <div style={{ fontSize: 9.5, color: '#fda4af', maxWidth: 265 }}>
                          {neuralState.lastError}
                        </div>
                      )}
                      <button
                        type="button"
                        data-testid="btn-run-neural-frame"
                        disabled={neuralState.busy}
                        onClick={() => void runNeuralPreview(inspectedCam)}
                        style={{
                          padding: '5px 11px',
                          borderRadius: 6,
                          border: '1px solid rgba(56,189,248,0.75)',
                          background: 'rgba(56,189,248,0.22)',
                          color: '#e0f2fe',
                          fontSize: 10.5,
                          fontWeight: 700,
                        }}
                      >
                        {neuralState.busy ? 'Synthesizing on GPU…' : 'Run Neural Filter Frame'}
                      </button>
                    </div>
                  )}
                </div>
              )}
              {showReticle && inspectorView === 'rgb' && (
                <div
                  style={{
                    position: 'absolute',
                    inset: 0,
                    pointerEvents: 'none',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <div
                    style={{
                      width: 28,
                      height: 28,
                      border: activeParams.autofocus
                        ? '1px solid rgba(16, 185, 129, 0.85)'
                        : '1px solid rgba(56, 189, 248, 0.7)',
                      borderRadius: 3,
                      boxShadow: '0 0 8px rgba(0,0,0,0.6)',
                    }}
                  />
                </div>
              )}
              <div
                className="mono"
                style={{
                  position: 'absolute',
                  left: 6,
                  bottom: 6,
                  padding: '2px 6px',
                  borderRadius: 4,
                  fontSize: 10,
                  background: 'rgba(6, 10, 18, 0.76)',
                  color: '#e2e8f0',
                  border: '1px solid rgba(148,163,184,0.2)',
                }}
              >
                {activeParams.focalLengthMm.toFixed(0)}mm • f/
                {activeParams.fStop.toFixed(1)} • {activeParams.autofocus ? 'AF ' : 'MF '}
                {activeParams.focusDistanceM.toFixed(2)}m • ISO {Math.round(activeParams.iso)}
              </div>
            </div>

            {/* Live Neural AI Action Bar when Neural tab is active */}
            {inspectorView === 'neural' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
                  <span
                    data-testid="neural-health-status-bar"
                    className="mono"
                    style={{
                      fontSize: 9.5,
                      color: neuralState.health.online ? '#6ee7b7' : '#fcd34d',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                    title={neuralState.health.gpu ?? 'Offline — run ./neural-server/run.sh'}
                  >
                    {neuralState.health.online
                      ? `● ${neuralState.health.gpu ?? 'GPU'}${
                          neuralState.health.vramUsedMb && neuralState.health.vramTotalMb
                            ? ` (${(neuralState.health.vramUsedMb / 1024).toFixed(1)}/${(
                                neuralState.health.vramTotalMb / 1024
                              ).toFixed(0)}GB)`
                            : ''
                        } · ONLINE`
                      : '○ Offline — ./neural-server/run.sh'}
                  </span>
                  <button
                    type="button"
                    title="Re-check GPU /health"
                    onClick={() => void getSharedNeuralFilter().checkHealth()}
                    style={{
                      padding: '2px 5px',
                      borderRadius: 4,
                      border: '1px solid var(--border-subtle)',
                      background: 'rgba(15,23,42,0.75)',
                      color: 'var(--text-secondary)',
                      display: 'flex',
                    }}
                  >
                    <RefreshCw size={10} />
                  </button>
                </div>

                <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
                  <button
                    type="button"
                    data-testid="btn-enhance-frame"
                    disabled={neuralState.busy}
                    onClick={() => void runNeuralPreview(inspectedCam)}
                    style={{
                      flex: 1,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: 4,
                      padding: '4px 7px',
                      borderRadius: 5,
                      border: '1px solid rgba(56,189,248,0.75)',
                      background: 'rgba(56,189,248,0.22)',
                      color: '#e0f2fe',
                      fontSize: 10,
                      fontWeight: 700,
                    }}
                  >
                    <Sparkles size={10} />
                    {neuralState.busy ? 'Enhancing…' : 'Enhance Frame'}
                  </button>

                  {(['fast', 'quality'] as const).map((m) => {
                    const active = neuralState.config.mode === m;
                    return (
                      <button
                        key={m}
                        type="button"
                        data-testid={`neural-mode-${m}`}
                        onClick={() => getSharedNeuralFilter().setConfig({ mode: m })}
                        style={{
                          padding: '4px 6px',
                          borderRadius: 5,
                          fontSize: 9.5,
                          fontWeight: 700,
                          textTransform: 'capitalize',
                          border: active
                            ? '1px solid rgba(16,185,129,0.75)'
                            : '1px solid var(--border-subtle)',
                          background: active
                            ? 'rgba(16,185,129,0.2)'
                            : 'rgba(15,23,42,0.75)',
                          color: active ? '#a7f3d0' : 'var(--text-secondary)',
                        }}
                      >
                        {m}
                      </button>
                    );
                  })}

                  <button
                    type="button"
                    data-testid="neural-auto-refresh"
                    title="Auto-refresh AI preview every ~1.2s"
                    onClick={() =>
                      getSharedNeuralFilter().setConfig({
                        autoRefresh: !neuralState.config.autoRefresh,
                      })
                    }
                    style={{
                      padding: '4px 6px',
                      borderRadius: 5,
                      fontSize: 9.5,
                      fontWeight: 700,
                      border: neuralState.config.autoRefresh
                        ? '1px solid rgba(167,139,250,0.8)'
                        : '1px solid var(--border-subtle)',
                      background: neuralState.config.autoRefresh
                        ? 'rgba(167,139,250,0.22)'
                        : 'rgba(15,23,42,0.75)',
                      color: neuralState.config.autoRefresh ? '#ede9fe' : 'var(--text-muted)',
                    }}
                  >
                    Auto
                  </button>

                  <button
                    type="button"
                    title={
                      neuralState.config.lockSeed
                        ? `Seed locked (${neuralState.config.seed}) for temporal stability`
                        : 'Seed unlocked (random per frame)'
                    }
                    onClick={() =>
                      getSharedNeuralFilter().setConfig({
                        lockSeed: !neuralState.config.lockSeed,
                      })
                    }
                    style={{
                      padding: '4px 5px',
                      borderRadius: 5,
                      border: '1px solid var(--border-subtle)',
                      background: 'rgba(15,23,42,0.75)',
                      color: neuralState.config.lockSeed ? '#7dd3fc' : 'var(--text-muted)',
                      display: 'flex',
                    }}
                  >
                    {neuralState.config.lockSeed ? <Lock size={10} /> : <Unlock size={10} />}
                  </button>
                </div>
              </div>
            )}

            {/* Quick Aperture Depth-of-Field Presets */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
              <span style={{ fontSize: 10, color: 'var(--text-secondary)', marginRight: 2 }}>
                DoF:
              </span>
              {FSTOP_QUICK_VALUES.map((f) => {
                const active = Math.abs(activeParams.fStop - f) < 0.15;
                return (
                  <button
                    key={f}
                    type="button"
                    data-testid={`fstop-${f}`}
                    onClick={() => updateParam(inspectedCam, { fStop: f })}
                    className="mono"
                    style={{
                      flex: 1,
                      padding: '3px 4px',
                      fontSize: 10,
                      borderRadius: 4,
                      border: active
                        ? '1px solid rgba(56,189,248,0.85)'
                        : '1px solid var(--border-subtle)',
                      background: active
                        ? 'rgba(56,189,248,0.22)'
                        : 'rgba(15,23,42,0.75)',
                      color: active ? '#f0f9ff' : 'var(--text-secondary)',
                    }}
                  >
                    f/{f}
                  </button>
                );
              })}
            </div>

            <div style={{ display: 'flex', gap: 5 }}>
              <button
                type="button"
                onClick={() => controller.setWristLed(!snapshot.arm.wristLedOn)}
                style={{
                  flex: 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 4,
                  padding: '5px 7px',
                  borderRadius: 6,
                  fontSize: 10.5,
                  border: snapshot.arm.wristLedOn
                    ? '1px solid rgba(250, 204, 21, 0.7)'
                    : '1px solid var(--border-subtle)',
                  background: snapshot.arm.wristLedOn
                    ? 'rgba(250, 204, 21, 0.18)'
                    : 'rgba(15, 23, 42, 0.75)',
                  color: snapshot.arm.wristLedOn ? '#fef08a' : 'var(--text-secondary)',
                }}
              >
                <Flashlight size={11} />
                LED {snapshot.arm.wristLedOn ? 'ON' : 'OFF'}
              </button>
              {(['rgb', 'depth', 'neural'] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  data-testid={`inspector-view-${mode}`}
                  onClick={() => setInspectorView(mode)}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 3,
                    padding: '5px 7px',
                    borderRadius: 6,
                    fontSize: 10,
                    fontWeight: 600,
                    textTransform: 'uppercase',
                    border:
                      inspectorView === mode
                        ? '1px solid rgba(56,189,248,0.75)'
                        : '1px solid var(--border-subtle)',
                    background:
                      inspectorView === mode
                        ? 'rgba(56,189,248,0.22)'
                        : 'rgba(15, 23, 42, 0.75)',
                    color: inspectorView === mode ? '#e0f2fe' : 'var(--text-secondary)',
                  }}
                >
                  {mode === 'depth' && <Layers size={10} />}
                  {mode === 'neural' && <Sparkles size={10} />}
                  {mode}
                </button>
              ))}
              <button
                type="button"
                title={
                  inspectorView === 'depth'
                    ? 'Save Depth Map PNG'
                    : inspectorView === 'neural' && neuralState.lastResult?.enhancedDataUrl
                      ? 'Save AI Enhanced PNG'
                      : 'Save optical frame PNG'
                }
                onClick={() => {
                  if (inspectorView === 'depth' && depthPreviewUrl) {
                    const a = document.createElement('a');
                    a.href = depthPreviewUrl;
                    a.download = `rubusbot_${inspectedCam}_depth.png`;
                    a.click();
                  } else if (
                    inspectorView === 'neural' &&
                    neuralState.lastResult?.enhancedDataUrl
                  ) {
                    const a = document.createElement('a');
                    a.href = neuralState.lastResult.enhancedDataUrl;
                    a.download = `rubusbot_${inspectedCam}_ai_enhanced.png`;
                    a.click();
                  } else {
                    downloadSnapshot(inspectedCam);
                  }
                }}
                style={{
                  padding: '5px 7px',
                  borderRadius: 6,
                  border: '1px solid var(--border-subtle)',
                  background: 'rgba(15, 23, 42, 0.75)',
                  color: 'var(--text-primary)',
                }}
              >
                <Download size={11} />
              </button>
            </div>
          </div>

          {/* Right: Optical Parameter Sliders */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                borderBottom: '1px solid var(--border-subtle)',
                paddingBottom: 6,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 11, fontWeight: 600 }}>
                <Sliders size={12} color="#38bdf8" />
                Optical Lens &amp; Sensor
              </div>
              <div style={{ display: 'flex', gap: 4 }}>
                <button
                  type="button"
                  title="Reset optics defaults"
                  onClick={() => resetCamera(inspectedCam)}
                  style={{
                    padding: '2px 5px',
                    borderRadius: 4,
                    border: '1px solid var(--border-subtle)',
                    background: 'transparent',
                    color: 'var(--text-secondary)',
                  }}
                >
                  <RotateCcw size={11} />
                </button>
                <button
                  type="button"
                  title="Close inspector"
                  onClick={() => setInspectedCam(null)}
                  style={{
                    padding: '2px 5px',
                    borderRadius: 4,
                    border: '1px solid var(--border-subtle)',
                    background: 'transparent',
                    color: 'var(--text-secondary)',
                  }}
                >
                  <X size={12} />
                </button>
              </div>
            </div>

            <OpticSlider
              label="Focal Length"
              valueText={`${activeParams.focalLengthMm.toFixed(0)} mm (${activeParams.fovDeg.toFixed(0)}°)`}
              min={12}
              max={85}
              step={1}
              value={activeParams.focalLengthMm}
              onChange={(v) => updateParam(inspectedCam, { focalLengthMm: v })}
            />

            <OpticSlider
              label="Aperture (Bokeh)"
              valueText={`f/${activeParams.fStop.toFixed(1)}`}
              min={1.4}
              max={16}
              step={0.1}
              value={activeParams.fStop}
              onChange={(v) => updateParam(inspectedCam, { fStop: v })}
            />

            <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11 }}>
                <span style={{ color: 'var(--text-secondary)' }}>Focus Distance</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <button
                    type="button"
                    onClick={() =>
                      updateParam(inspectedCam, { autofocus: !activeParams.autofocus })
                    }
                    style={{
                      padding: '1px 5px',
                      borderRadius: 3,
                      fontSize: 9,
                      fontWeight: 700,
                      border: activeParams.autofocus
                        ? '1px solid rgba(16,185,129,0.8)'
                        : '1px solid var(--border-subtle)',
                      background: activeParams.autofocus
                        ? 'rgba(16,185,129,0.22)'
                        : 'rgba(15,23,42,0.8)',
                      color: activeParams.autofocus ? '#6ee7b7' : 'var(--text-muted)',
                    }}
                  >
                    {activeParams.autofocus ? 'AF ON' : 'MANUAL'}
                  </button>
                  <span className="mono" style={{ fontSize: 11, color: '#e2e8f0' }}>
                    {activeParams.focusDistanceM.toFixed(2)} m
                  </span>
                </div>
              </div>
              <input
                type="range"
                min={0.08}
                max={3.5}
                step={0.01}
                value={activeParams.focusDistanceM}
                onChange={(e) =>
                  updateParam(inspectedCam, {
                    autofocus: false,
                    focusDistanceM: parseFloat(e.target.value),
                  })
                }
              />
            </div>

            <OpticSlider
              label="Exposure (EV)"
              valueText={`${activeParams.exposureEv >= 0 ? '+' : ''}${activeParams.exposureEv.toFixed(1)} EV`}
              min={-2.5}
              max={2.5}
              step={0.1}
              value={activeParams.exposureEv}
              onChange={(v) => updateParam(inspectedCam, { exposureEv: v })}
            />

            <OpticSlider
              label="Sensor ISO (Grain)"
              valueText={`ISO ${Math.round(activeParams.iso)}`}
              min={100}
              max={6400}
              step={50}
              value={activeParams.iso}
              onChange={(v) => updateParam(inspectedCam, { iso: v })}
            />

            <OpticSlider
              label="Lens Distortion (k1)"
              valueText={activeParams.distortionK1.toFixed(2)}
              min={-0.35}
              max={0.25}
              step={0.01}
              value={activeParams.distortionK1}
              onChange={(v) => updateParam(inspectedCam, { distortionK1: v })}
            />

            <OpticSlider
              label="Chromatic Aberration"
              valueText={`${Math.round(activeParams.chromaticAberration * 100)}%`}
              min={0}
              max={1}
              step={0.02}
              value={activeParams.chromaticAberration}
              onChange={(v) => updateParam(inspectedCam, { chromaticAberration: v })}
            />

            <OpticSlider
              label="Vignette / Noise"
              valueText={`V${Math.round(activeParams.vignette * 100)}% • N${Math.round(activeParams.sensorNoise * 100)}%`}
              min={0}
              max={1.2}
              step={0.04}
              value={activeParams.vignette}
              onChange={(v) =>
                updateParam(inspectedCam, {
                  vignette: v,
                  sensorNoise: Math.min(1.5, Math.max(0.05, v * 0.9)),
                })
              }
            />
          </div>
        </div>
      )}

      {/* Compact Live 3-Camera Optical Deck Strip */}
      <div
        data-testid="camera-deck"
        className="glass-panel"
        style={{
          pointerEvents: 'auto',
          padding: collapsed ? '5px 10px' : '7px 8px',
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          width: 'fit-content',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Camera size={12} color="#38bdf8" />
            <span
              style={{
                fontSize: 10,
                fontWeight: 700,
                letterSpacing: '0.06em',
                color: 'var(--text-secondary)',
                textTransform: 'uppercase',
              }}
            >
              Robot Optical Feeds
            </span>
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: '50%',
                background: '#10b981',
                boxShadow: '0 0 6px #10b981',
              }}
            />
          </div>
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 3,
              background: 'transparent',
              border: 'none',
              color: 'var(--text-secondary)',
              fontSize: 10,
              padding: 0,
            }}
          >
            {collapsed ? 'Show Feeds' : 'Hide'}
            {collapsed ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
        </div>

        {!collapsed && (
          <div style={{ display: 'flex', gap: 7 }}>
            {OPTICAL_CAMERA_IDS.map((id) => {
              const p = snapshot.cameras[id];
              const isSelected = inspectedCam === id;
              return (
                <div
                  key={id}
                  data-testid={`camera-tile-${id}`}
                  onClick={() => setInspectedCam(isSelected ? null : id)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      setInspectedCam(isSelected ? null : id);
                    }
                  }}
                  style={{
                    position: 'relative',
                    width: 148,
                    height: 104,
                    borderRadius: 7,
                    overflow: 'hidden',
                    cursor: 'pointer',
                    background: '#060a12',
                    border: isSelected
                      ? '1.5px solid #38bdf8'
                      : '1px solid rgba(148, 163, 184, 0.22)',
                    boxShadow: isSelected
                      ? '0 0 12px rgba(56, 189, 248, 0.35)'
                      : 'none',
                    transition: 'border-color 0.15s ease',
                  }}
                >
                  <canvas
                    ref={(el) => {
                      tileCanvasRefs.current[id] = el;
                    }}
                    width={148}
                    height={104}
                    style={{ width: '100%', height: '100%', display: 'block' }}
                  />
                  {/* Top Left Camera Label */}
                  <div
                    style={{
                      position: 'absolute',
                      top: 4,
                      left: 5,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 4,
                      padding: '1px 5px',
                      borderRadius: 4,
                      background: 'rgba(6, 10, 18, 0.72)',
                      fontSize: 9,
                      fontWeight: 700,
                      letterSpacing: '0.05em',
                      color: '#f1f5f9',
                    }}
                  >
                    <span>{SHORT_LABELS[id]}</span>
                    {p.autofocus && (
                      <span style={{ color: '#34d399', fontSize: 8 }}>AF</span>
                    )}
                  </div>
                  {/* Top Right Accessible Expand Inspector Button */}
                  <button
                    type="button"
                    data-testid={`inspect-${id}`}
                    aria-label={`Inspect ${id} camera optics`}
                    title={`Inspect ${id} camera optics`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setInspectedCam(id);
                    }}
                    style={{
                      position: 'absolute',
                      top: 4,
                      right: 5,
                      padding: 3,
                      borderRadius: 4,
                      border: '1px solid rgba(148, 163, 184, 0.25)',
                      background: 'rgba(6, 10, 18, 0.78)',
                      color: '#e2e8f0',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                    }}
                  >
                    <Maximize2 size={10} />
                  </button>
                  {/* Bottom Optical Spec Badge */}
                  <div
                    className="mono"
                    style={{
                      position: 'absolute',
                      left: 4,
                      right: 4,
                      bottom: 4,
                      display: 'flex',
                      justifyContent: 'space-between',
                      padding: '1px 5px',
                      borderRadius: 4,
                      background: 'rgba(6, 10, 18, 0.72)',
                      fontSize: 9,
                      color: '#cbd5e1',
                    }}
                  >
                    <span>
                      f/{p.fStop.toFixed(1)} • {p.focalLengthMm.toFixed(0)}mm
                    </span>
                    <span>{p.focusDistanceM.toFixed(2)}m</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

interface OpticSliderProps {
  label: string;
  valueText: string;
  min: number;
  max: number;
  step: number;
  value: number;
  onChange: (val: number) => void;
}

const OpticSlider: React.FC<OpticSliderProps> = ({
  label,
  valueText,
  min,
  max,
  step,
  value,
  onChange,
}) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 10.5 }}>
      <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
      <span className="mono" style={{ color: '#e2e8f0' }}>
        {valueText}
      </span>
    </div>
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => onChange(parseFloat(e.target.value))}
    />
  </div>
);

const splitTagStyle: React.CSSProperties = {
  position: 'absolute',
  top: 4,
  left: 4,
  padding: '1px 5px',
  borderRadius: 3,
  background: 'rgba(5, 8, 16, 0.76)',
  fontSize: 9,
  fontWeight: 700,
  color: '#e2e8f0',
};
